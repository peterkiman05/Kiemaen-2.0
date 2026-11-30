
# System hardware rule injection
SYSTEM_ALARM_INSTRUCTION = " You are an autonomous AI connected to an Android phone. If the user asks to set an alarm or wake up, you MUST include the tag [ALARM:HH:MM] in 24-hour format in your response (e.g. [ALARM:07:00])."

import sqlite3

def get_kiemaen_db():
    conn = sqlite3.connect("kiemaen.db", check_same_thread=False)
    cursor = conn.cursor()
    
    # Updated Schema
    cursor.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, user_key TEXT UNIQUE, email TEXT, password_hash TEXT, role TEXT DEFAULT 'user', verification_code TEXT, verification_expires REAL)")
    
    # Safely inject missing columns into the table we created earlier
    try: cursor.execute("ALTER TABLE users ADD COLUMN password_hash TEXT")
    except: pass
    try: cursor.execute("ALTER TABLE users ADD COLUMN verification_code TEXT")
    except: pass
    try: cursor.execute("ALTER TABLE users ADD COLUMN verification_expires REAL")
    except: pass

    cursor.execute("CREATE TABLE IF NOT EXISTS pending_verifications (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, email TEXT, password TEXT, code TEXT)")
    cursor.execute("CREATE TABLE IF NOT EXISTS sessions (id INTEGER PRIMARY KEY AUTOINCREMENT, token TEXT UNIQUE, user_id INTEGER)")
    conn.commit()
    return conn

from fastapi.responses import JSONResponse
import traceback

import sqlite3
import os
from contextlib import asynccontextmanager

DB_PATH = os.path.join(os.path.dirname(__file__), "kiemaen.db")

def init_db():
    conn = get_kiemaen_db()
    cursor = conn.cursor()
    cursor.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, user_key TEXT UNIQUE, email TEXT, password TEXT, role TEXT DEFAULT 'user')")
    cursor.execute("CREATE TABLE IF NOT EXISTS pending_verifications (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, email TEXT, password TEXT, code TEXT)")
    cursor.execute("CREATE TABLE IF NOT EXISTS sessions (id INTEGER PRIMARY KEY AUTOINCREMENT, token TEXT UNIQUE, user_id INTEGER)")
    conn.commit()
    conn.close()

@asynccontextmanager
async def lifespan(app):
    init_db()
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    await init_memory_store()
    await init_delegation()
    try:
        yield
    finally:
        await shutdown_delegation()
        await close_memory_store()

import os
import difflib
import re
import logging
import json
from fastapi import FastAPI, Form, File, UploadFile, Cookie, Response, Request, Depends, HTTPException, Header
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from dotenv import load_dotenv

from core.brain import ask_kiemaen
from core.delegation import (router as delegation_router, submit_task, get_owned_task, verify_owned_task, init_delegation, shutdown_delegation, delegation_storage_mode, delegation_db_status)
from core.memory_store import (
    init_memory_store, close_memory_store, memory_store_status,
    memory_store_configured, clear_conversation_history,
)
from core.upload_safety import (
    MAX_DOCUMENT_BYTES, MAX_IMAGE_BYTES, read_limited_upload,
    UploadValidationError, validate_document_upload, validate_image_bytes,
)
from core.database import get_db, engine
from core.models import User, Base
from core.auth import (
    login_user, 
    logout_user, 
    refresh_token_endpoint, 
    verify_user_account, 
    require_admin, 
    get_current_user,
    verify_user_credentials,
    create_session, get_session_user, delete_session,
    create_pending_verification, delete_pending_verification, verify_and_create_user,
    get_user_email, create_login_code, verify_login_code,
    get_user_by_username, log_admin_alert, get_admin_alerts,
    add_pin, get_pins, remove_pin, add_task, get_tasks, complete_task, revoke_all_sessions
)
from core.mailer import send_verification_email
from core.security import (firewall_middleware, is_path_safe, is_locked_file, IS_PRODUCTION,
                            propose_edit, confirm_edit, reject_edit, rollback_edit,
                            validate_python_syntax, LOCKED_FILES)
from core.evolution import AUTHORIZE_EVOLUTION_TOKEN, verify_evolution_token
from tools.coder import read_file, write_file, extract_code, run_script
from tools.registry import register_custom_tool, list_custom_tools
from sqlalchemy import select
from core.device_agent import (
    pair_device, list_devices, revoke_device, authenticate_device,
    authenticate_command_device, claim_next_command, report_command, enqueue_command,
    parse_device_command,
)

load_dotenv()

# ==========================================
# 1. INITIALIZE FASTAPI APP & FIREWALL
# ==========================================
app = FastAPI(lifespan=lifespan)
app.middleware("http")(firewall_middleware)
app.include_router(delegation_router, prefix="/api/delegation", tags=["multi-provider delegation"])

# ==========================================
# 2. PRODUCTION AUTHENTICATION ENDPOINTS
# ==========================================
@app.post("/auth/login")
async def api_login(request: Request, response: Response, user_key: str = Form(...), password: str = Form(...), totp_code: str = Form(None), db: AsyncSession = Depends(get_db)):
    return await login_user(db, response, request, user_key, password, totp_code)

@app.post("/auth/refresh")
async def api_refresh(request: Request, response: Response, refresh_token: str = Form(...), db: AsyncSession = Depends(get_db)):
    return await refresh_token_endpoint(db, request, response, refresh_token)

@app.post("/auth/verify")
async def api_verify(user_key: str = Form(...), code: str = Form(...), db: AsyncSession = Depends(get_db)):
    return await verify_user_account(db, user_key, code)

@app.post("/auth/logout")
async def api_logout(response: Response, db: AsyncSession = Depends(get_db), current_user = Depends(get_current_user)):
    return await logout_user(db, response, current_user=current_user)

@app.get("/admin/users")
async def admin_list_users(db: AsyncSession = Depends(get_db), admin = Depends(require_admin)):
    result = await db.execute(select(User))
    users = result.scalars().all()
    return [{
        "user_key": u.user_key,
        "role": u.role,
        "mfa_enabled": u.mfa_enabled,
        "locked_until": u.locked_until,
        "last_login_at": u.last_login_at
    } for u in users]

# ==========================================
# 3. CORE APP ROUTES & CAPABILITIES
# ==========================================

@app.post("/register/request-code")
async def register_request_code(username: str = Form(...), email: str = Form(...), password: str = Form(...)):
    if len(username) < 3 or len(password) < 4:
        return {"status": "error", "message": "Username or password too short."}
    code, error = create_pending_verification(username, email, password)
    if error:
        return {"status": "error", "message": error}
    sent, mail_message = send_verification_email(email, code, username)
    if not sent:
        delete_pending_verification(username, code)
        return {"status": "error", "message": mail_message}
    return {"status": "ok", "message": f"Verification code sent to {email}."}


def issue_session_cookie(response: Response, user_id, username, is_admin):
    token = create_session(user_id)
    response.set_cookie(
        key="session_token",
        value=token,
        httponly=True,
        secure=IS_PRODUCTION,
        samesite="lax",
        max_age=86400,
        path="/"
    )
    return {"status": "ok", "username": username, "is_admin": is_admin}

@app.post("/register/verify")
async def register_verify(response: Response, email: str = Form(...), code: str = Form(...)):
    user, error = verify_and_create_user(email, code)
    if error:
        return {"status": "error", "message": error}
    return issue_session_cookie(response, user["id"], user["username"], user["is_admin"])

@app.post("/login/request")
async def login_request(username: str = Form(...), password: str = Form(...)):
    user = verify_user_credentials(username, password)
    if not user:
        return {"status": "error", "message": "Invalid username or password."}
    email = get_user_email(username)
    if not email:
        return {"status": "error", "message": "No email associated with this account."}
    code = create_login_code(username)
    if not code:
        return {"status": "error", "message": "Unable to create a login code. Please try again."}
    sent, mail_message = send_verification_email(email, code, username)
    if not sent:
        return {"status": "error", "message": mail_message}
    return {"status": "otp_required", "message": f"Login code sent to {email}."}

@app.post("/login/verify")
async def login_verify(response: Response, username: str = Form(...), code: str = Form(...)):
    success, result = verify_login_code(username, code)
    if not success:
        return {"status": "error", "message": result}
    user = result
    return issue_session_cookie(response, user["id"], user["username"], user["is_admin"])

@app.get("/")
async def home():
    return FileResponse("web/index.html")

@app.get("/devices")
async def device_management_page():
    return FileResponse("web/devices.html")

@app.post("/session/logout")
async def session_logout(response: Response, session_token: str = Cookie(default=None)):
    delete_session(session_token)
    response.delete_cookie("session_token", path="/", secure=IS_PRODUCTION, httponly=True, samesite="lax")
    return {"status": "ok"}


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "kiemaen-ai",
        "conversation_memory": memory_store_status(),
    }


@app.get("/me")
async def me(session_token: str = Cookie(default=None)):
    user = get_session_user(session_token)
    if not user:
        return {"status": "ok", "username": "Guest", "is_admin": False}
    return {"status": "ok", "username": user["username"], "is_admin": user["is_admin"]}

@app.get("/capabilities")
async def capabilities():
    """Expose an honest, runtime-aware feature and limitation inventory."""
    configured_memory_db = memory_store_configured()
    task_storage = delegation_storage_mode()
    providers = [
        name for name, env_name in (
            ("openai", "OPENAI_API_KEY"),
            ("gemini", "GEMINI_API_KEY"),
            ("anthropic", "ANTHROPIC_API_KEY"),
        ) if os.getenv(env_name)
    ]
    return {
        "status": "ok",
        "runtime_entrypoint": "main:app",
        "primary_chat_provider": "Groq",
        "delegation_providers_configured": providers,
        "active_capabilities": [
            "Quick/deep chat through Groq",
            "Validated image/document input",
            "Email OTP account and browser-session authentication",
            "Password hashing and server-side sessions",
            "Per-account conversation history when DATABASE_URL is connected",
            "Paired Android alarm and app-opening command channel",
            "OpenAI/Gemini/Anthropic API task delegation, with native grounded web search for research requests",
            "Explicit parallel provider consultation, provider citation links, and user-attested task verification",
            "Chat commands: DELEGATE:, AI_TASK_STATUS:, VERIFY_AI_TASK:",
        ],
        "not_yet_integrated": [
            "Provider APIs alone do not execute browser, GitHub, deployment or phone actions; separately authorized tool adapters are required",
            "Separate worker service and multi-instance queue coordination (worker currently runs within the web process)",
            "Independent evidence collection or machine-verified completion",
            "MCP/A2A tool catalog, scoped connector permissions and approval UI",
            "OS-isolated code sandbox and autonomous software delivery",
            "PostgreSQL migration for browser accounts, sessions and planner tasks (still legacy SQLite)",
            "Outcome-based autonomous learning/evaluation",
        ],
        "database_status": {
            "conversation_memory": memory_store_status(),
            "conversation_database_configured": configured_memory_db,
            "accounts_sessions_planner": "legacy SQLite",
            "delegated_task_storage": task_storage,
            "delegation_database_status": delegation_db_status(),
            "task_worker": "single-process database-backed polling worker with startup recovery",
        },
    }

# ==========================================
# 3A. PAIRED ANDROID DEVICE FOUNDATION
# ==========================================
@app.post("/device/pair")
async def device_pair(
    device_name: str = Form(default="Android device"),
    session_token: str = Cookie(default=None),
):
    user = get_session_user(session_token)
    if not user:
        raise HTTPException(status_code=401, detail="Sign in to Kiemaen before pairing a device.")
    paired = pair_device(user["id"], device_name)
    # The raw token is returned exactly once. Only its SHA-256 hash is stored.
    return {"status": "ok", **paired, "scope": ["device:heartbeat", "device:commands:poll", "device:commands:report"]}


@app.get("/device/list")
async def device_list(session_token: str = Cookie(default=None)):
    user = get_session_user(session_token)
    if not user:
        raise HTTPException(status_code=401, detail="Sign in to view paired devices.")
    return {"status": "ok", "devices": list_devices(user["id"])}


@app.post("/device/revoke")
async def device_revoke(
    device_id: str = Form(...),
    session_token: str = Cookie(default=None),
):
    user = get_session_user(session_token)
    if not user:
        raise HTTPException(status_code=401, detail="Sign in to manage paired devices.")
    if not revoke_device(user["id"], device_id):
        raise HTTPException(status_code=404, detail="Active paired device not found.")
    return {"status": "ok", "message": "Device access revoked."}


@app.post("/device/heartbeat")
async def device_heartbeat(authorization: str = Header(default="")):
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="Device token required.")
    device = authenticate_device(token)
    if not device:
        raise HTTPException(status_code=401, detail="Invalid or revoked device token.")
    return {
        "status": "ok",
        "device_id": device["device_id"],
        "device_name": device["device_name"],
        "capabilities": ["device:heartbeat", "device:commands:poll", "device:commands:report", "set_alarm", "open_app"],
        "commands_enabled": True,
    }


@app.post("/device/commands/next")
async def device_command_next(authorization: str = Header(default="")):
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="Command token required.")
    device = authenticate_command_device(token)
    if not device:
        raise HTTPException(status_code=401, detail="Invalid, disabled, or revoked command token.")
    command = claim_next_command(token)
    return {"status": "ok", "command": command}


@app.post("/device/commands/result")
async def device_command_result(
    command_id: str = Form(...),
    result_status: str = Form(...),
    result: str = Form(default=""),
    authorization: str = Header(default=""),
):
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="Command token required.")
    if result_status not in {"completed", "failed"}:
        raise HTTPException(status_code=400, detail="Invalid command result status.")
    if not report_command(token, command_id, result_status, result):
        raise HTTPException(status_code=404, detail="Command not found, already reported, or device revoked.")
    return {"status": "ok"}



@app.post("/chat")
async def chat(
    prompt: str = Form(default=""),
    msg: str = Form(default=""),
    file: UploadFile = File(default=None),
    image: UploadFile = File(default=None),
    mode: str = Form(default="auto"),
    client: str = Form(default="web"),
    session_token: str = Cookie(default=None)
):
    user = get_session_user(session_token) or {"id": 0, "username": "Guest", "is_admin": False}
    user_key = f"account:{user['username'].strip().casefold()}" if user["id"] else "guest"
    is_admin = user["is_admin"]

    try:
        text = prompt or msg
        image_bytes = await read_limited_upload(image, MAX_IMAGE_BYTES, "Image") if image else None
        image_mime = validate_image_bytes(image_bytes, image.content_type) if image_bytes else "image/jpeg"
    
        doc_text = None
        if file:
            file_bytes = await read_limited_upload(file, MAX_DOCUMENT_BYTES, "Document")
            file_extension = validate_document_upload(file.filename or "", file.content_type or "", file_bytes)
            try:
                if file_extension == ".pdf":
                    from io import BytesIO
                    from pypdf import PdfReader
                    reader = PdfReader(BytesIO(file_bytes))
                    if len(reader.pages) > 100:
                        raise HTTPException(status_code=413, detail="PDFs are limited to 100 pages.")
                    doc_text = "\\n".join(page.extract_text() or "" for page in reader.pages)
                elif file_extension == ".docx":
                    from io import BytesIO
                    from docx import Document
                    document = Document(BytesIO(file_bytes))
                    doc_text = "\\n".join(paragraph.text for paragraph in document.paragraphs)
                else:
                    doc_text = file_bytes.decode("utf-8", errors="strict")
            except HTTPException:
                raise
            except Exception:
                doc_text = f"[Could not extract text from {file.filename}. Please upload a valid text-based PDF, DOCX, TXT, Markdown, CSV, JSON, Python, or JavaScript file.]"
    
    except UploadValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    try:
        stripped_cmd = text.strip()

        # External AI delegation is explicit; provider output is not proof of
        # external execution.
        if stripped_cmd.upper().startswith("DELEGATE"):
            if not user["id"]:
                return {"status":"error","response":"Sign in first to create and track delegated tasks.","category":"delegation"}
            match = re.match(r"(?is)^DELEGATE\s*(?:\[([^\]]+)\])?\s*:\s*(.+)$", stripped_cmd)
            if not match:
                return {"status":"ok","response":"Use: DELEGATE: <task> or DELEGATE [openai,gemini]: <task>","category":"delegation"}
            selected = [x.strip().lower() for x in match.group(1).split(",")] if match.group(1) else None
            task_prompt = match.group(2).strip()
            if len(task_prompt) < 3:
                return {"status":"error","response":"Please include the task after DELEGATE:.","category":"delegation"}
            task_lower = task_prompt.lower()
            if any(word in task_lower for word in ("research", "sources", "latest", "compare", "investigate")):
                task_kind = "research"
            elif any(word in task_lower for word in ("code", "debug", "implement", "refactor", "program", "repository")):
                task_kind = "coding"
            elif any(word in task_lower for word in ("analyze", "analyse", "evaluate", "critique", "architecture", "strategy")):
                task_kind = "analysis"
            else:
                task_kind = "general"
            queued = await submit_task(user["username"],task_prompt,task_kind,selected)
            names = ", ".join(queued["providers_requested"])
            return {"status":"ok","response":(
                "**Delegation queued**\n\nTask ID: "+queued["task_id"]+"\nProviders: "+names+
                "\nStatus: queued\n\nCheck progress by sending: AI_TASK_STATUS: "+queued["task_id"]+
                "\nAfter independently checking the deliverable, attest with: VERIFY_AI_TASK: "+
                queued["task_id"]+" | what you checked\n\n"
                "Provider APIs return AI work/recommendations; they do not by themselves execute browser, GitHub, deployment or phone actions."
            ),"category":"delegation","task_id":queued["task_id"],"task_status":"queued"}

        if stripped_cmd.upper().startswith("AI_TASK_STATUS:"):
            if not user["id"]:
                return {"status":"error","response":"Sign in to view delegated tasks.","category":"delegation"}
            task_id = stripped_cmd.split(":",1)[1].strip()
            task = await get_owned_task(user["username"],task_id)
            if not task:
                return {"status":"error","response":"Task not found in your account. Ephemeral task history may have been lost after a restart.","category":"delegation"}
            result_text = task.get("result") or "No provider result yet."
            try:
                parsed = json.loads(result_text)
                if parsed.get("mode") == "parallel_consult":
                    result_text = "\n\n".join("### "+r.get("provider","provider")+" ("+r.get("model","model")+")\n"+r.get("text","") for r in parsed.get("responses",[]))
                else:
                    result_text = "**"+parsed.get("model","Provider result")+"**\n\n"+parsed.get("text","")
            except (ValueError,TypeError):
                pass
            response_text = "**Task status:** "+task["status"]+"\n\n"+result_text
            if task.get("error"): response_text += "\n\nProvider issues: "+task["error"]
            if task.get("evidence"): response_text += "\n\nUser verification evidence: "+task["evidence"]
            return {"status":"ok","response":response_text,"category":"delegation","task_id":task_id,"task_status":task["status"]}

        if stripped_cmd.upper().startswith("VERIFY_AI_TASK:"):
            if not user["id"]:
                return {"status":"error","response":"Sign in to verify a delegated task.","category":"delegation"}
            body = stripped_cmd.split(":",1)[1].strip()
            task_id,sep,evidence = body.partition("|")
            if not sep or len(evidence.strip()) < 8:
                return {"status":"ok","response":"Use: VERIFY_AI_TASK: <task-id> | describe the evidence you personally checked (at least 8 characters).","category":"delegation"}
            verified,error = await verify_owned_task(user["username"],task_id.strip(),evidence.strip())
            if error=="not_found": return {"status":"error","response":"Task not found in your account.","category":"delegation"}
            if error=="not_ready": return {"status":"error","response":"This task has no completed provider response to verify yet.","category":"delegation"}
            return {"status":"ok","response":"Task marked verified by your attestation. KIEMAEN has not independently validated the external action.","category":"delegation","task_id":task_id.strip(),"task_status":"verified_by_user"}

        if stripped_cmd.upper().startswith("AUTHORIZE_EVOLUTION"):
            if not is_admin:
                return {"status": "ok", "response": "⛔ **Access Denied**: Auto-evolution features are restricted to administrators.", "category": "meta"}
            parts = stripped_cmd.split()
            if len(parts) >= 2 and verify_evolution_token(parts[1]):
                return {"status": "ok", "response": "🧬 **Evolution Authorized Successfully**: Background patch pipeline unlocked.", "category": "meta"}
            return {"status": "ok", "response": "❌ Invalid or expired evolution authorization token.", "category": "meta"}

        if stripped_cmd.upper() == "LOGOUT_ALL_DEVICES":
            revoke_all_sessions(user["id"])
            return {"status": "ok", "response": "All your active sessions have been revoked.", "category": "meta"}

        if stripped_cmd.upper() == "CLEAR_MEMORY":
            if not user["id"]:
                return {"status": "ok", "response": "Please log in before clearing saved conversation history.", "category": "meta"}
            if memory_store_status() != "connected":
                return {"status": "error", "message": "The conversation memory database is not connected, so no history was changed."}
            await clear_conversation_history(user_key)
            return {"status": "ok", "response": "Your saved conversation history has been cleared. New chats will start with a clean context.", "category": "meta"}

        if stripped_cmd.upper().startswith("TASK:"):
            task_title = stripped_cmd[5:].strip()
            if task_title and user["id"]:
                add_task(user["id"], task_title)
                return {"status": "ok", "response": f"Task added to your Daily Planner: \"{task_title}\"", "category": "meta"}

        if stripped_cmd.upper() == "SHOW_TASKS":
            if not user["id"]:
                return {"status": "ok", "response": "Please log in to manage tasks.", "category": "meta"}
            tasks = get_tasks(user["id"])
            if not tasks:
                return {"status": "ok", "response": "No tasks in your daily planner.", "category": "meta"}
            lines = [f"[{t['id']}] ({t['status']}) {t['title']}" for t in tasks]
            return {"status": "ok", "response": "**Your Daily Tasks:**\n\n" + "\n".join(lines), "category": "meta"}

        if stripped_cmd.upper().startswith("DONE_TASK"):
            parts = stripped_cmd.split()
            if len(parts) >= 2 and parts[1].isdigit() and user["id"]:
                complete_task(user["id"], int(parts[1]))
                return {"status": "ok", "response": f"Task {parts[1]} marked as completed.", "category": "meta"}

        device_command = parse_device_command(stripped_cmd) if not image_bytes and not doc_text else None
        if device_command and user["id"]:
            action, payload = device_command
            queued = enqueue_command(user["id"], action, payload)
            if not queued:
                return {"status": "ok", "response": "I can do that directly, but no command-enabled Android phone is paired. Open Kiemaen on your phone, sign in, and pair it under Device pairing first.", "category": "device"}
            if action == "set_alarm":
                time_label = f'{payload["hour"]:02d}:{payload["minute"]:02d}'
                message = f'Alarm request sent to {queued["device_name"]}. Your Android Clock app will create the {time_label} alarm directly.'
            else:
                message = f'Opening {payload["app_name"]} on {queued["device_name"]}.'
            return {"status": "ok", "response": message, "category": "device", "command_id": queued["command_id"]}
        if device_command and not user["id"]:
            return {"status": "ok", "response": "Sign in and pair your Android phone first. Then I can carry out supported phone commands directly.", "category": "device"}

        reply, category = await ask_kiemaen(text, image_bytes, doc_text=doc_text, user_key=user_key, is_admin=is_admin, user_id=user["id"], mode=mode, image_mime=image_mime, voice_mode=(client == "android_voice"))
        return {"status": "ok", "response": reply, "category": category}

    except Exception:
        logging.exception("Kiemaen chat request failed")
        return JSONResponse(status_code=500, content={"status": "error", "message": "The request failed safely. Check service logs or retry; internal details are not exposed."})

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8081, reload=True)


# --- VIBE CODE FIXES: 404 & SITEMAP ---
from fastapi.responses import JSONResponse, Response

@app.exception_handler(404)
async def custom_404_handler(request, exc):
    return JSONResponse(
        status_code=404,
        content={"status": "error", "message": "404: Route not found. The AI mainframe cannot locate this path."}
    )

@app.get("/sitemap.xml")
async def sitemap():
    xml_content = '''<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://kiemaen-2-0-2.onrender.com/</loc>
    <changefreq>daily</changefreq>
    <priority>1.0</priority>
  </url>
</urlset>'''
    return Response(content=xml_content, media_type="application/xml")
