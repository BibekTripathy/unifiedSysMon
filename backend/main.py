from fastapi import FastAPI, Form, HTTPException, Depends, Path, Query, Request, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import os
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from typing import Literal
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
import jwt
import psutil
import docker.errors
import threading
from contextlib import asynccontextmanager

# Internal imports
from modules.scanner import scan_listening_ports
from modules.mapper import processes_map
from database import engine, Base, get_db, SessionLocal
from modules.system_utils import get_cpu_info, get_memory_info, get_disk_info, get_network_info, get_uptime
from modules.system_utils import (
    get_swap_info, get_disk_io, get_load_avg, get_temperatures, get_host_info,
)
from modules.process_service import process_service
from modules.docker_service import docker_service, DockerUnavailable
from modules.login_limiter import LoginLimiter, client_key
from modules.body_limit import BodyLimitMiddleware
from modules.security_headers import add_security_headers
from modules.loopback_host import LoopbackHostMiddleware
from modules.safe_json import SafeJSONResponse
from modules import netscan
from modules.netscan_jobs import (job_manager, TooManyJobs,
                                  DEFAULT_MAX_JOBS_PER_USER, DEFAULT_MAX_JOBS)
from utils.logger import logger, uvicorn_log_config
import models
import auth
import settings
import secrets as _secrets
import time
import uvicorn

# Create the database tables if they don't exist
models.Base.metadata.create_all(bind=engine)

@asynccontextmanager
async def lifespan(app: FastAPI):
    warn_if_secret_key_is_weak()
    warn_if_local_token_is_ignored()
    db = SessionLocal()
    try:
        bootstrap_accounts(db)
    finally:
        db.close()
    yield
    # Stop running network scans and their background thread on shutdown.
    job_manager.shutdown()


app = FastAPI(
    lifespan=lifespan,
    title="Unified Monitor API",
    description="API for monitoring ports and system stats",
    version=settings.APP_VERSION,
    default_response_class=SafeJSONResponse,
    # None removes a page; its path then behaves like any other frontend route.
    docs_url="/docs" if settings.DOCS_ENABLED else None,
    redoc_url="/redoc" if settings.DOCS_ENABLED else None,
    openapi_url="/openapi.json" if settings.DOCS_ENABLED else None,
)



# --- ERROR MAPPING ---
# Services let exceptions through; these handlers turn them into status codes. The
# response never carries the exception text, only a fixed message.
def _error(status_code: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": message})


@app.exception_handler(psutil.NoSuchProcess)
def _no_such_process(request: Request, exc: Exception):
    logger.warning("psutil.NoSuchProcess on %s %s", request.method, request.url.path, exc_info=exc)
    return _error(404, "Process not found")


@app.exception_handler(psutil.AccessDenied)
def _access_denied(request: Request, exc: Exception):
    logger.warning("psutil.AccessDenied on %s %s", request.method, request.url.path, exc_info=exc)
    return _error(403, "Permission denied")


@app.exception_handler(PermissionError)
def _permission_error(request: Request, exc: Exception):
    logger.warning("PermissionError on %s %s", request.method, request.url.path, exc_info=exc)
    return _error(403, "Permission denied")


@app.exception_handler(docker.errors.NotFound)
def _docker_not_found(request: Request, exc: Exception):
    return _error(404, "Container not found")


@app.exception_handler(DockerUnavailable)
def _docker_unavailable(request: Request, exc: Exception):
    return _error(503, "Docker is not available")


# The largest real request (a network scan) is about 5 KB.
MAX_BODY_BYTES = 1024 * 1024

# Added first, so it is the innermost layer: CORS wraps it and browsers can read the 413.
app.add_middleware(BodyLimitMiddleware, max_bytes=MAX_BODY_BYTES)


# Catch-all for unexpected errors. An `Exception` handler would run in Starlette's
# outermost ServerErrorMiddleware, outside CORS, so browsers would see the 500 as an
# opaque network error. This middleware is added before CORSMiddleware, which makes
# CORS wrap it and put its headers on our 500.
@app.middleware("http")
async def _unexpected_errors(request: Request, call_next):
    try:
        return await call_next(request)
    except Exception as exc:
        logger.error(
            "Unhandled error on %s %s", request.method, request.url.path, exc_info=exc
        )
        return _error(500, "Internal server error")


def configure_browser_access(app: FastAPI, desktop: bool) -> None:
    """Decides what web pages in a browser may do with this backend."""
    if desktop:
        # The desktop UI calls through the Tauri shell, not the browser, so no web page
        # has any reason to reach this backend: no CORS, and loopback names only.
        app.add_middleware(LoopbackHostMiddleware)
    else:
        # The browser UI calls other servers when you switch between them.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )


# Added after the catch-all above, so CORS wraps it.
configure_browser_access(app, settings.IS_DESKTOP)


# Added last, so it is the outer layer and also covers errors and CORS preflights.
@app.middleware("http")
async def _security_headers(request: Request, call_next):
    response = await call_next(request)
    add_security_headers(request.url.path, response.headers)
    return response

# OAuth2 setup: This tells FastAPI where the client should go to get a token.
# It makes the Swagger UI (/docs, when turned on) automatically support an "Authorize" button.
# auto_error=False so a missing header falls through to the token check below
# instead of being rejected before we get a look at it.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/login", auto_error=False)


class LocalUser:
    """
    Stand-in identity for the desktop app. The Tauri shell starts the backend with a
    random UNIFIEDSYSMON_LOCAL_TOKEN, which is accepted only in desktop mode and only on
    loopback connections -- so the person sitting at the machine is not asked to register
    an account to look at their own system, while every server deployment still requires
    a JWT login.
    """
    id = 0
    username = "local"
    is_local = True


def _is_loopback(request: Request) -> bool:
    client = request.client
    return bool(client) and client.host in settings.LOOPBACK_HOSTS


# --- AUTHENTICATION DEPENDENCY ---
def get_current_user(
    request: Request,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
):
    """
    This function acts as a guard/bouncer. 
    Any endpoint that has this as a dependency will REQUIRE a valid token.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not token:
        raise credentials_exception

    # Desktop shortcut: constant-time compare, desktop mode and loopback only. In server
    # mode a reverse proxy on the same machine makes every caller look like loopback.
    if settings.IS_DESKTOP and settings.LOCAL_TOKEN and _is_loopback(request):
        # Bytes, because compare_digest raises on non-ASCII text.
        if _secrets.compare_digest(token.encode(), settings.LOCAL_TOKEN.encode()):
            return LocalUser()

    try:
        # Decode the token using our secret key
        payload = jwt.decode(token, auth.SECRET_KEY, algorithms=[auth.ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except jwt.PyJWTError:
        raise credentials_exception

    if db.get(models.RevokedToken, auth.token_fingerprint(token)) is not None:
        raise credentials_exception
        
    # Check if the user actually exists in the database
    user = db.query(models.User).filter(models.User.username == username).first()
    if user is None:
        raise credentials_exception
    return user


# --- PUBLIC ENDPOINTS ---

def count_users(db: Session) -> int:
    """The one place that counts accounts; decides whether registration is still open."""
    return db.query(models.User).count()


@app.get("/api/info")
def get_instance_info(db: Session = Depends(get_db)):
    """
    Unauthenticated identity of this instance: name, version, OS and whether a login
    is required. The target switcher in the UI calls this when you add a server, to
    confirm the address is reachable and to label it with the real hostname.
    """
    info = settings.describe()
    info["docker_available"] = docker_service.get_client() is not None
    # Only true on a fresh instance, where the first account still has to be made.
    info["registration_open"] = count_users(db) == 0
    # Fresh server that wants a setup code (the desktop app is set up by its own shell).
    info["setup_required"] = (not settings.IS_DESKTOP) and info["registration_open"]
    return {"status": "success", "data": info}


MIN_PASSWORD_LENGTH = 8
_register_lock = threading.Lock()


def warn_if_secret_key_is_weak() -> None:
    """
    Only warns: refusing or replacing the key would log everyone out. The key itself
    is never logged.
    """
    if settings.is_weak_secret_key(settings.SECRET_KEY):
        logger.error(
            "UNIFIEDSYSMON_SECRET_KEY is shorter than %d bytes, so login tokens can be "
            "forged. Use a long random value (openssl rand -hex 32) or remove it to have "
            "one generated. Changing the key logs everyone out.", settings.MIN_SECRET_KEY_BYTES)


def warn_if_local_token_is_ignored() -> None:
    """
    Tells an operator who set the desktop token on a server why it gets 401. The token
    itself is never logged.
    """
    if settings.LOCAL_TOKEN and not settings.IS_DESKTOP:
        logger.warning(
            "UNIFIEDSYSMON_LOCAL_TOKEN is set but ignored: it works in desktop mode only. "
            "Log in with an account instead.")


def bootstrap_accounts(db: Session) -> None:
    """
    Run at startup. On a fresh server, create the admin from the environment if it is
    configured; otherwise print the setup code the first person must enter.
    """
    if settings.IS_DESKTOP:
        return  # the desktop app signs the local user in itself

    with _register_lock:
        if count_users(db) > 0:
            return  # never add or change accounts that already exist

        username = settings.ADMIN_USERNAME
        password = settings.ADMIN_PASSWORD
        if username and password:
            if len(password) < MIN_PASSWORD_LENGTH:
                logger.error(
                    "UNIFIEDSYSMON_ADMIN_PASSWORD is shorter than %d characters; "
                    "no admin account was created.", MIN_PASSWORD_LENGTH)
            elif len(password.encode("utf-8")) > auth.MAX_PASSWORD_BYTES:
                logger.error(
                    "UNIFIEDSYSMON_ADMIN_PASSWORD is longer than %d bytes; "
                    "no admin account was created.", auth.MAX_PASSWORD_BYTES)
            else:
                db.add(models.User(username=username,
                                   hashed_password=auth.get_password_hash(password)))
                db.commit()
                logger.warning("Admin account '%s' was created from the environment.", username)
                return
        elif username or password:
            logger.error(
                "Set both UNIFIEDSYSMON_ADMIN_USERNAME and UNIFIEDSYSMON_ADMIN_PASSWORD "
                "to create an admin from the environment; only one is set, so none was created.")

    # Still no accounts: show the setup code where the operator will look.
    if settings.SETUP_CODE_REJECTED:
        logger.error(
            "UNIFIEDSYSMON_SETUP_CODE was ignored: it needs at least %d letters or digits "
            "(spaces and dashes do not count). A random setup code is used instead.",
            settings.MIN_SETUP_CODE_LENGTH)
    bar = "=" * 60
    logger.warning(
        "\n%s\n  FIRST-RUN SETUP\n  No account exists yet. Open this server in the app and\n"
        "  enter this setup code to create the admin account:\n\n      %s\n%s",
        bar, settings.SETUP_CODE, bar)


@app.post("/api/register")
def register_user(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    setup_code: str = Form(""),
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
):
    """
    Registers a new user.

    This service can kill processes and control containers, so registration is not
    open. The first account on a fresh instance needs the setup code printed in the
    server's logs: merely reaching the port first is not enough to claim the server.
    After that only an existing user may add another. Without this, anyone who found
    an exposed instance could simply sign themselves up.
    """
    # Cheap auth check first, so unauthenticated callers get 401 before any bcrypt work.
    if count_users(db) > 0:
        get_current_user(request=request, token=token, db=db)
    else:
        # Wrong guesses share the login limiter, so the code cannot be brute-forced.
        # Even the desktop local token does not replace the code here.
        client = client_key(request.client.host if request.client else "unknown")
        wait = login_limiter.seconds_blocked(client)
        if wait:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many failed attempts. Try again in {wait} seconds.",
            )
        given = settings.normalise_setup_code(setup_code)
        expected = settings.normalise_setup_code(settings.SETUP_CODE)
        # An empty code never matches, even if the expected one is somehow empty too.
        if not given or not expected or not _secrets.compare_digest(
            given.encode(), expected.encode()
        ):
            login_limiter.record_failure(client)
            raise HTTPException(
                status_code=403,
                detail="That setup code is not right. Check the server's logs for the current one.",
            )

    if len(form_data.password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(
            status_code=400,
            detail=f"Password must be at least {MIN_PASSWORD_LENGTH} characters.",
        )
    if len(form_data.password.encode("utf-8")) > auth.MAX_PASSWORD_BYTES:
        raise HTTPException(
            status_code=400,
            detail=f"Password must be at most {auth.MAX_PASSWORD_BYTES} bytes.",
        )

    # Hash outside the lock: it is slow and needs no shared state.
    hashed_password = auth.get_password_hash(form_data.password)

    # The "is an account allowed?" check and the insert are one step, so two first
    # requests cannot both see an empty table. The loser sees one account and is
    # treated like any registration without a login (401).
    with _register_lock:
        if count_users(db) > 0:
            # Reuses the normal auth path, so a desktop loopback token counts too.
            get_current_user(request=request, token=token, db=db)

        existing_user = db.query(models.User).filter(models.User.username == form_data.username).first()
        if existing_user:
            raise HTTPException(status_code=400, detail="Username already registered")

        new_user = models.User(username=form_data.username, hashed_password=hashed_password)
        db.add(new_user)
        db.commit()
        db.refresh(new_user)

    return {"msg": f"User {new_user.username} successfully created!"}

MAX_LOGIN_FAILURES = 10
LOGIN_LOCKOUT_SECONDS = 300

# Failed logins per client address, in memory only and bounded in size.
login_limiter = LoginLimiter(
    max_failures=MAX_LOGIN_FAILURES, lockout_seconds=LOGIN_LOCKOUT_SECONDS
)


def reset_runtime_state() -> None:
    """Clear in-memory state between runs. Later milestones extend this for any state they add."""
    login_limiter.clear()
    process_service.reset_priming()
    docker_service.reset()
    job_manager.reset()


@app.post("/api/login")
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """
    Verifies credentials and issues a JWT token.
    """
    client = client_key(request.client.host if request.client else "unknown")
    # Counted before the slow password check, so guesses sent together are all counted.
    # A correct password clears the count below.
    wait = login_limiter.begin_attempt(client)
    if wait:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed attempts. Try again in {wait} seconds.",
        )

    # Find user in DB
    user = db.query(models.User).filter(models.User.username == form_data.username).first()
    
    # Always check a password, even with no such user, so both take the same time.
    hashed = user.hashed_password if user else auth.DUMMY_PASSWORD_HASH
    password_ok = auth.verify_password(form_data.password, hashed)
    if not user or not password_ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    login_limiter.record_success(client)
        
    # Valid credentials! Create the token.
    access_token = auth.create_access_token(data={"sub": user.username})
    
    return {"access_token": access_token, "token_type": "bearer"}


@app.post("/api/logout")
def logout(
    current_user=Depends(get_current_user),
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
):
    """Ends this one session: the token is refused from now on. Other logins stay."""
    # The desktop token is not a login session, so there is nothing to end.
    if not getattr(current_user, "is_local", False):
        # get_current_user has already verified the token.
        payload = jwt.decode(token, auth.SECRET_KEY, algorithms=[auth.ALGORITHM])
        # Expired tokens are refused anyway, so their rows are no longer needed.
        db.query(models.RevokedToken).filter(models.RevokedToken.expires_at <= time.time()).delete()
        db.merge(models.RevokedToken(token_hash=auth.token_fingerprint(token),
                                     expires_at=payload.get("exp")))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # the same token was logged out by another request just now
    return {"msg": "Logged out"}


# --- PROTECTED ENDPOINTS ---

@app.get("/api/scan")
def get_scan_results(current_user: models.User = Depends(get_current_user)):
    """
    This endpoint is protected! Notice the `Depends(get_current_user)` parameter.
    If the request doesn't have a valid JWT token, FastAPI will block it before 
    it even reaches this code.
    """
    # One dict per request: each PID is looked up once, and requests never share it.
    process_cache = {}
    raw_ports = scan_listening_ports(process_cache)
    if not raw_ports:
        return {"status": "success", "data": [], "message": "No listening ports found"}

    mapped_ports = processes_map(raw_ports, process_cache)
    return {"status": "success", "data": mapped_ports, "total": len(mapped_ports)}

_failed_collectors = set()


def _safe_collect(name, collect, fallback):
    """Run one optional collector; on failure return fallback.

    A broken sensor must not take down the whole metrics poll. The error is
    logged only the first time per collector, since the poll runs every 3 s.
    """
    try:
        return collect()
    except Exception as exc:
        if name not in _failed_collectors:
            _failed_collectors.add(name)
            logger.warning("metrics collector %s failed: %s", name, exc)
        return fallback


@app.get("/api/metrics")
def get_system_metrics(current_user: models.User = Depends(get_current_user)):
    """
    Returns full system stats. Requires valid JWT authentication.

    Fields: cpu, memory, disk, network, uptime, sampled_at, plus
    swap {total, used, percent}, disk_io {read_bytes, write_bytes} or null,
    load_avg [1m, 5m, 15m] or null, temperatures {group: celsius} (may be
    empty) and host {hostname, os, arch, cpu_count, cpu_model}.
    A failing optional collector reports null (or {} / host fields) instead
    of failing the request.
    """
    data = {
        "cpu": get_cpu_info(),
        "memory": get_memory_info(),
        "disk": get_disk_info(),
        "network": get_network_info(),
        "uptime": get_uptime(),
        # Lets clients compute rates over the real sampling interval.
        "sampled_at": time.time(),
        "swap": _safe_collect("swap", get_swap_info, None),
        "disk_io": _safe_collect("disk_io", get_disk_io, None),
        "load_avg": _safe_collect("load_avg", get_load_avg, None),
        "temperatures": _safe_collect("temperatures", get_temperatures, {}),
        "host": _safe_collect("host", get_host_info, None),
    }
    return {"status": "success", "data": data}

@app.get("/api/processes")
def get_processes(
    limit: int = Query(50, ge=1, le=500),
    current_user: models.User = Depends(get_current_user),
):
    data = process_service.list_processes(limit)
    return {"status": "success", "data": data}

@app.post("/api/processes/{pid}/kill")
def kill_proc(pid: int = Path(..., ge=0), current_user: models.User = Depends(get_current_user)):
    # Checked per request, before the target is looked up.
    if pid in process_service.protected_pids():
        raise HTTPException(
            status_code=403,
            detail="Refusing to terminate this service or one of its parent processes.",
        )
    msg = process_service.kill_process(pid)
    return {"status": "success", "message": msg}

@app.get("/api/docker/containers")
def get_docker_containers(current_user: models.User = Depends(get_current_user)):
    data = docker_service.list_containers()
    return {"status": "success", "data": data}

class DockerActionRequest(BaseModel):
    action: Literal["start", "stop", "restart", "remove"]

@app.post("/api/docker/containers/{container_id}/control")
def control_docker_container(container_id: str, req: DockerActionRequest, current_user: models.User = Depends(get_current_user)):
    msg = docker_service.manage_container(container_id, req.action)
    return {"status": "success", "message": msg}

@app.get("/api/docker/containers/{container_id}/logs")
def get_docker_logs(
    container_id: str,
    tail: int = Query(100, ge=1, le=5000),
    current_user: models.User = Depends(get_current_user),
):
    logs = docker_service.get_container_logs(container_id, tail=tail)
    return {"status": "success", "logs": logs}


# --- NETWORK SCAN ---

class NetscanRequest(BaseModel):
    targets: str = Field(..., max_length=4096)
    ports: str = Field("top100", max_length=1024)
    concurrency: int = Field(netscan.DEFAULT_CONCURRENCY,
                             ge=netscan.MIN_CONCURRENCY, le=netscan.MAX_CONCURRENCY)
    timeout_ms: int = Field(netscan.DEFAULT_TIMEOUT_MS,
                            ge=netscan.MIN_TIMEOUT_MS, le=netscan.MAX_TIMEOUT_MS)
    banner: bool = False


def _env_number(name, default, cast, maximum=None):
    """A setting read per request; missing, invalid, not above 0 or above `maximum` gives the default."""
    try:
        value = cast(settings.env(name))
    except (TypeError, ValueError):
        return default
    # Comparisons with NaN are false, so NaN falls through to the default too.
    if value > 0 and (maximum is None or value <= maximum):
        return value
    return default


# These handlers are plain `def`, so FastAPI runs them in a worker thread: the blocking
# DNS lookup while planning cannot stall the event loop.
@app.post("/api/netscan", status_code=202)
def start_netscan(req: NetscanRequest, current_user=Depends(get_current_user)):
    # Read per request so the setting can change without a restart.
    allow_public = settings.env("NETSCAN_ALLOW_PUBLIC") == "1"
    lookup_deadline = _env_number("NETSCAN_LOOKUP_DEADLINE",
                                  netscan.DEFAULT_LOOKUP_DEADLINE_SECONDS, float,
                                  netscan.MAX_LOOKUP_DEADLINE_SECONDS)
    try:
        plan = netscan.build_plan(req.targets, req.ports,
                                  resolver=job_manager.resolver, allow_public=allow_public,
                                  lookup_deadline=lookup_deadline)
    except netscan.TargetNotAllowed as exc:
        raise HTTPException(
            status_code=403,
            detail=str(exc),
        )
    except netscan.NetscanError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    max_per_user = _env_number("NETSCAN_MAX_JOBS_PER_USER", DEFAULT_MAX_JOBS_PER_USER, int)
    max_total = _env_number("NETSCAN_MAX_JOBS", DEFAULT_MAX_JOBS, int)
    try:
        data = job_manager.start(current_user.id, plan, req.targets, req.ports,
                                 req.concurrency, req.timeout_ms, req.banner,
                                 max_per_user=max_per_user, max_total=max_total)
    except TooManyJobs as exc:
        raise HTTPException(status_code=429, detail=str(exc))
    return {"status": "success", "data": data}


@app.get("/api/netscan")
def list_netscans(current_user=Depends(get_current_user)):
    return {"status": "success", "data": job_manager.list(current_user.id)}


@app.get("/api/netscan/{job_id}")
def get_netscan(job_id: str, include: str | None = None,
                current_user=Depends(get_current_user)):
    data = job_manager.get(current_user.id, job_id, include_all=(include == "all"))
    if data is None:
        raise HTTPException(status_code=404, detail="Scan not found")
    return {"status": "success", "data": data}


@app.delete("/api/netscan/{job_id}")
def cancel_netscan(job_id: str, current_user=Depends(get_current_user)):
    data = job_manager.cancel(current_user.id, job_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Scan not found")
    return {"status": "success", "data": data}


# --- FRONTEND (STATIC FILES) ---
import sys
if settings.FRONTEND_DIST:
    frontend_dist = settings.FRONTEND_DIST
elif getattr(sys, 'frozen', False):
    base_dir = sys._MEIPASS
    frontend_dist = os.path.join(base_dir, "frontend", "dist")
else:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    frontend_dist = os.path.join(base_dir, "..", "frontend", "dist")

def list_built_files(root):
    """{"path/in/url": file on disk} for every file of the frontend build."""
    files = {}
    for folder, _, names in os.walk(root):
        for name in names:
            path = os.path.join(folder, name)
            # A link in the build that points outside it is left out.
            if os.path.realpath(path).startswith(root + os.sep):
                files[os.path.relpath(path, root).replace(os.sep, "/")] = path
    return files


if os.path.exists(frontend_dist):
    app.mount("/assets", StaticFiles(directory=os.path.join(frontend_dist, "assets")), name="assets")
    
    _dist_root = os.path.realpath(frontend_dist)
    _index_file = os.path.join(_dist_root, "index.html")
    # Listed once at startup. Request text is only looked up here and never becomes part
    # of a file system path: on Windows just resolving \\\\host\\share connects to that
    # host, and `..` could read files outside the build, such as the signing key.
    _built_files = list_built_files(_dist_root)

    @app.get("/{full_path:path}")
    def serve_frontend(full_path: str):
        # Allow API calls to 404 naturally
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")

        # Anything that is not a built file is a client-side route: hand back the SPA shell.
        return FileResponse(_built_files.get(full_path, _index_file))

if __name__ == "__main__":
    # Development entrypoint. The packaged binary and the desktop sidecar go through
    # server.py instead, which parses CLI flags before this module is imported.
    # proxy_headers=False for the same reason as in server.py: X-Forwarded-For is not trusted.
    uvicorn.run("main:app", host=settings.HOST, port=settings.PORT, reload=not settings.IS_FROZEN,
                log_config=uvicorn_log_config(), proxy_headers=False)
