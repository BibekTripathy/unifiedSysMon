"""M1 item 13: the container list makes one sparse API call and nothing else."""
from modules.docker_service import docker_service

ID_WEB = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
ID_DB = "ffeeddccbbaa99887766554433221100"


def sparse(cid, name, image, state, status):
    return {"Id": cid, "Names": [f"/{name}"], "Image": image, "State": state, "Status": status}


EXPECTED = [
    {"id": ID_WEB[:12], "name": "web", "status": "running", "image": "nginx:1.25",
     "state": {"Running": True, "Status": "running"}},
    {"id": ID_DB[:12], "name": "db", "status": "exited", "image": "postgres:16",
     "state": {"Running": False, "Status": "exited"}},
]


def load(fake):
    fake.sparse_attrs = [
        sparse(ID_WEB, "web", "nginx:1.25", "running", "Up 2 hours"),
        sparse(ID_DB, "db", "postgres:16", "exited", "Exited (0) 3 days ago"),
    ]


def test_list_containers_is_one_sparse_call(counting_docker):
    load(counting_docker)
    items = docker_service.list_containers()
    assert counting_docker.api_calls == [("containers.list", {"all": True, "sparse": True})]
    assert counting_docker.image_reads == []
    assert items == EXPECTED


def test_endpoint_returns_the_same_items(logged_in_client, counting_docker):
    load(counting_docker)
    r = logged_in_client.get("/api/docker/containers")
    assert r.status_code == 200
    assert r.json()["data"] == EXPECTED
    assert counting_docker.api_calls == [("containers.list", {"all": True, "sparse": True})]
    assert counting_docker.image_reads == []


def test_empty_list(counting_docker):
    assert docker_service.list_containers() == []
    assert counting_docker.api_calls == [("containers.list", {"all": True, "sparse": True})]
