"""In-memory limiter for failed logins, bounded in size and safe across threads."""
import ipaddress
import threading
import time
from collections import OrderedDict

# Shared entry for addresses that do not fit in a full table of locked-out clients.
OVERFLOW_KEY = "<overflow>"


def client_key(address):
    """
    What the lockout counts for a client address. One IPv6 customer normally owns a
    whole /64, so counting single addresses would let them use a new one per guess.
    """
    try:
        ip = ipaddress.ip_address(address.split("%")[0])  # drop the zone, e.g. %eth0
    except ValueError:
        return address
    if ip.version == 4:
        return address
    if ip.ipv4_mapped:  # an IPv4 client on a dual-stack socket
        return str(ip.ipv4_mapped)
    return str(ipaddress.ip_network((ip, 64), strict=False))


class LoginLimiter:
    """
    Counts failed logins per client address. An address is blocked once `max_failures`
    failures fall within `lockout_seconds` of its first failure. The table holds at most
    `max_entries` addresses plus one shared overflow entry, so a flood of new addresses
    cannot grow memory or push an existing lockout out.
    """

    def __init__(self, max_entries=10_000, max_failures=10, lockout_seconds=300, clock=None):
        self.max_entries = max_entries
        self.max_failures = max_failures
        self.lockout_seconds = lockout_seconds
        self._clock = clock  # None means time.monotonic(), looked up at each call
        self._lock = threading.Lock()
        # address -> [failures, first_failure_at]; insertion order = oldest first
        self._entries = OrderedDict()

    def _now(self):
        return self._clock() if self._clock else time.monotonic()

    def __len__(self):
        with self._lock:
            return len(self._entries)

    def clear(self):
        with self._lock:
            self._entries.clear()

    def _expired(self, entry, now):
        return now - entry[1] > self.lockout_seconds

    def _locked(self, entry, now):
        return entry[0] >= self.max_failures and not self._expired(entry, now)

    def _real_count(self):
        return len(self._entries) - (1 if OVERFLOW_KEY in self._entries else 0)

    def _victim(self, now):
        """Key to evict: an expired entry first, else the oldest one not locked out."""
        # Linear scan under the lock: fine, it is bounded by max_entries and only
        # runs when the table is full.
        for key, entry in self._entries.items():
            if key != OVERFLOW_KEY and self._expired(entry, now):
                return key
        for key, entry in self._entries.items():
            if key != OVERFLOW_KEY and not self._locked(entry, now):
                return key
        return None

    def _key_for(self, address, now, make_room):
        """Entry key that tracks `address`: its own, or the overflow entry when full."""
        if address in self._entries:
            return address
        if self._real_count() < self.max_entries:
            return address
        victim = self._victim(now)
        if victim is None:
            return OVERFLOW_KEY
        if make_room:
            del self._entries[victim]
            return address
        return address  # reading: it would get a fresh entry

    def seconds_blocked(self, address):
        """Seconds left before `address` may try again; 0 when it may."""
        with self._lock:
            return self._seconds_left(address, self._now())

    def record_failure(self, address):
        with self._lock:
            self._add_failure(address, self._now())

    def begin_attempt(self, address):
        """
        For a password check that is about to start. Returns the seconds left if
        `address` is blocked; otherwise counts this attempt and returns 0. Checking and
        counting under one lock means guesses sent together cannot all pass the check.
        Call record_success() if the password turns out to be right.
        """
        with self._lock:
            now = self._now()
            wait = self._seconds_left(address, now)
            if not wait:
                self._add_failure(address, now)
            return wait

    def record_success(self, address):
        with self._lock:
            key = self._key_for(address, self._now(), make_room=False)
            if key != OVERFLOW_KEY:
                self._entries.pop(address, None)
                return
            # The overflow entry is shared, so only take back this one attempt: other
            # people's failures must stay, and a right password must not add to them.
            entry = self._entries.get(OVERFLOW_KEY)
            if entry is not None:
                entry[0] -= 1
                if entry[0] <= 0:
                    del self._entries[OVERFLOW_KEY]

    # The two helpers below expect the caller to hold the lock.

    def _seconds_left(self, address, now):
        key = self._key_for(address, now, make_room=False)
        entry = self._entries.get(key)
        if entry is None:
            return 0
        if self._expired(entry, now):
            del self._entries[key]
            return 0
        if entry[0] < self.max_failures:
            return 0
        return int(self.lockout_seconds - (now - entry[1])) + 1

    def _add_failure(self, address, now):
        key = self._key_for(address, now, make_room=True)
        entry = self._entries.get(key)
        if entry is None or self._expired(entry, now):
            self._entries.pop(key, None)
            self._entries[key] = [1, now]
        else:
            entry[0] += 1
