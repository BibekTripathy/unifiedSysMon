import docker

from utils.logger import logger


class DockerUnavailable(Exception):
    """Docker is not installed, not running, or not reachable."""

class DockerService:
    def __init__(self):
        self.client = None
        self._factory = docker.from_env

    def set_docker_client_factory(self, factory):
        """Use `factory()` to build the client; None restores `docker.from_env`."""
        self._factory = factory or docker.from_env
        # A client built by the old factory must not outlive it.
        self.client = None

    def reset(self):
        """Drop the cached client and the custom factory."""
        self.set_docker_client_factory(None)

    def get_client(self):
        if self.client:
            try:
                self.client.ping()
                return self.client
            except Exception:
                self.client = None
        
        try:
            self.client = self._factory()
            self.client.ping()  # Verify connection
            return self.client
        except Exception as e:
            logger.warning("Docker connection error: %s", e)
            self.client = None
            return None

    def _require_client(self):
        client = self.get_client()
        if client is None:
            raise DockerUnavailable()
        return client

    def list_containers(self):
        """One API call; items are built from the sparse `attrs` only."""
        client = self._require_client()
        items = []
        for c in client.containers.list(all=True, sparse=True):
            attrs = c.attrs
            names = attrs.get("Names") or []
            state = attrs.get("State", "")
            items.append({
                "id": attrs["Id"][:12],
                "name": names[0].lstrip("/") if names else "",
                "status": state,
                "image": attrs.get("Image", ""),
                "state": {"Running": state == "running", "Status": state},
            })
        return items

    def manage_container(self, container_id, action):
        """Run `action` (start/stop/restart/remove); Docker errors propagate."""
        client = self._require_client()
        container = client.containers.get(container_id)
        if action == "start":
            container.start()
        elif action == "stop":
            container.stop()
        elif action == "restart":
            container.restart()
        elif action == "remove":
            container.remove(force=True)
        else:
            raise ValueError(f"Invalid action: {action}")
        return f"Container {action}ed successfully"

    def get_container_logs(self, container_id, tail=100):
        client = self._require_client()
        container = client.containers.get(container_id)
        return container.logs(tail=tail).decode("utf-8", errors="replace")

    def close(self):
        """Close the Docker client connection pool."""
        if self.client:
            try:
                self.client.close()
            except Exception:
                pass
            self.client = None

docker_service = DockerService()
