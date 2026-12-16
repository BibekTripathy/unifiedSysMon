from fastapi import FastAPI, HTTPException, Depends, Request, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import os
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy.orm import Session
import jwt

# Internal imports
from modules.scanner import scan_listening_ports
from modules.mapper import processes_map
from database import engine, Base, get_db
from modules.system_utils import get_cpu_info, get_memory_info, get_disk_info, get_network_info, get_uptime
from modules.process_service import process_service
from modules.docker_service import docker_service
import models
import auth
import settings
import secrets as _secrets
import time
import uvicorn

# Create the database tables if they don't exist
models.Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Unified Monitor API",
    description="API for monitoring ports and system stats",
    version=settings.APP_VERSION,
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# OAuth2 setup: This tells FastAPI where the client should go to get a token.
# It makes the Swagger UI (/docs) automatically support an "Authorize" button.
# auto_error=False so a missing header falls through to the desktop token check below
# instead of being rejected before we get a look at it.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/login", auto_error=False)


class LocalUser:
    """
    Stand-in identity for the desktop app. The Tauri shell starts the backend with a
    random UNIFIEDSYSMON_LOCAL_TOKEN, which is accepted only on loopback connections --
    so the person sitting at the machine is not asked to register an account to look
    at their own system, while every remote deployment still requires a JWT login.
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

    # Desktop shortcut: constant-time compare, loopback only.
    if settings.LOCAL_TOKEN and _is_loopback(request):
        if _secrets.compare_digest(token, settings.LOCAL_TOKEN):
            return LocalUser()

    try:
        # Decode the token using our secret key
        payload = jwt.decode(token, auth.SECRET_KEY, algorithms=[auth.ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except jwt.PyJWTError:
        raise credentials_exception
        
    # Check if the user actually exists in the database
    user = db.query(models.User).filter(models.User.username == username).first()
    if user is None:
        raise credentials_exception
    return user


# --- PUBLIC ENDPOINTS ---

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
    return {"status": "success", "data": info}


MIN_PASSWORD_LENGTH = 8


@app.post("/api/register")
def register_user(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
):
    """
    Registers a new user.

    This service can kill processes and control containers, so registration is not
    open: the first account on a fresh instance can be created by anyone who can
    reach it (there is nobody to authorise it yet), and after that only an existing
    user may add another. Without this, anyone who found an exposed instance could
    simply sign themselves up.
    """
    if count_users(db) > 0:
        # Reuses the normal auth path, so a desktop loopback token counts too.
        get_current_user(request=request, token=token, db=db)

    if len(form_data.password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(
            status_code=400,
            detail=f"Password must be at least {MIN_PASSWORD_LENGTH} characters.",
        )

    # Check if user already exists
    existing_user = db.query(models.User).filter(models.User.username == form_data.username).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Username already registered")
        
    # Hash the password and save to DB
    hashed_password = auth.get_password_hash(form_data.password)
    new_user = models.User(username=form_data.username, hashed_password=hashed_password)
    
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    
    return {"msg": f"User {new_user.username} successfully created!"}

def count_users(db: Session) -> int:
    """The one place that counts accounts; decides whether registration is still open."""
    return db.query(models.User).count()


# Failed logins per client address: (count, first_failure_at). In memory only, which
# is enough to make an online password guess impractical without adding a dependency
# or a table; it resets when the service restarts.
_FAILED_LOGINS: dict[str, tuple[int, float]] = {}


def reset_runtime_state() -> None:
    """Clear in-memory state between runs. Later milestones extend this for any state they add."""
    _FAILED_LOGINS.clear()
    process_service.reset_priming()
    docker_service.reset()


MAX_LOGIN_FAILURES = 10
LOGIN_LOCKOUT_SECONDS = 300


def _login_blocked(client: str) -> int:
    """Seconds the caller still has to wait, or 0 when they may try."""
    record = _FAILED_LOGINS.get(client)
    if not record:
        return 0
    failures, first_at = record
    elapsed = time.monotonic() - first_at
    if elapsed > LOGIN_LOCKOUT_SECONDS:
        del _FAILED_LOGINS[client]
        return 0
    if failures < MAX_LOGIN_FAILURES:
        return 0
    return int(LOGIN_LOCKOUT_SECONDS - elapsed) + 1


@app.post("/api/login")
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """
    Verifies credentials and issues a JWT token.
    """
    client = request.client.host if request.client else "unknown"
    wait = _login_blocked(client)
    if wait:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed attempts. Try again in {wait} seconds.",
        )

    # Find user in DB
    user = db.query(models.User).filter(models.User.username == form_data.username).first()
    
    # Check if user exists and password is correct
    if not user or not auth.verify_password(form_data.password, user.hashed_password):
        failures, first_at = _FAILED_LOGINS.get(client, (0, time.monotonic()))
        _FAILED_LOGINS[client] = (failures + 1, first_at)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    _FAILED_LOGINS.pop(client, None)
        
    # Valid credentials! Create the token.
    access_token = auth.create_access_token(data={"sub": user.username})
    
    return {"access_token": access_token, "token_type": "bearer"}


# --- PROTECTED ENDPOINTS ---

@app.get("/api/scan")
def get_scan_results(current_user: models.User = Depends(get_current_user)):
    """
    This endpoint is protected! Notice the `Depends(get_current_user)` parameter.
    If the request doesn't have a valid JWT token, FastAPI will block it before 
    it even reaches this code.
    """
    try:
        raw_ports = scan_listening_ports()
        if not raw_ports:
            return {"status": "success", "data": [], "message": "No listening ports found"}
        
        mapped_ports = processes_map(raw_ports)
        return {"status": "success", "data": mapped_ports, "total": len(mapped_ports)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/metrics")
def get_system_metrics(current_user: models.User = Depends(get_current_user)):
    """
    Returns full system stats (CPU, Memory, Disk, Network, Uptime)
    Requires valid JWT authentication.
    """
    try:
        data = {
            "cpu": get_cpu_info(),
            "memory": get_memory_info(),
            "disk": get_disk_info(),
            "network": get_network_info(),
            "uptime": get_uptime()
        }
        return {"status": "success", "data": data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/processes")
def get_processes(limit: int = 50, current_user: models.User = Depends(get_current_user)):
    try:
        data = process_service.list_processes(limit)
        return {"status": "success", "data": data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/processes/{pid}/kill")
def kill_proc(pid: int, current_user: models.User = Depends(get_current_user)):
    try:
        success, msg = process_service.kill_process(pid)
        if success:
            return {"status": "success", "message": msg}
        else:
            raise HTTPException(status_code=500, detail=msg)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/docker/containers")
def get_docker_containers(current_user: models.User = Depends(get_current_user)):
    try:
        data = docker_service.list_containers()
        return {"status": "success", "data": data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

class DockerActionRequest(BaseModel):
    action: str

@app.post("/api/docker/containers/{container_id}/control")
def control_docker_container(container_id: str, req: DockerActionRequest, current_user: models.User = Depends(get_current_user)):
    try:
        success, msg = docker_service.manage_container(container_id, req.action)
        if success:
            return {"status": "success", "message": msg}
        else:
            raise HTTPException(status_code=500, detail=msg)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/docker/containers/{container_id}/logs")
def get_docker_logs(container_id: str, tail: int = 100, current_user: models.User = Depends(get_current_user)):
    try:
        logs = docker_service.get_container_logs(container_id, tail=tail)
        return {"status": "success", "logs": logs}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))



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

if os.path.exists(frontend_dist):
    app.mount("/assets", StaticFiles(directory=os.path.join(frontend_dist, "assets")), name="assets")
    
    _dist_root = os.path.realpath(frontend_dist)
    _index_file = os.path.join(_dist_root, "index.html")

    @app.get("/{full_path:path}")
    def serve_frontend(full_path: str):
        # Allow API calls to 404 naturally
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")

        # The requested path is resolved and then checked to be inside the build
        # directory. Without this, `GET /../../backend/settings.py` reads any file
        # the process can - including the signing key, which is a full auth bypass.
        candidate = os.path.realpath(os.path.join(_dist_root, full_path))
        inside = candidate == _dist_root or candidate.startswith(_dist_root + os.sep)

        if full_path and inside and os.path.isfile(candidate):
            return FileResponse(candidate)
        # Anything else is a client-side route: hand back the SPA shell.
        return FileResponse(_index_file)

if __name__ == "__main__":
    # Development entrypoint. The packaged binary and the desktop sidecar go through
    # server.py instead, which parses CLI flags before this module is imported.
    uvicorn.run("main:app", host=settings.HOST, port=settings.PORT, reload=not settings.IS_FROZEN)
