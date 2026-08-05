import os
import json
import re
import uuid
import time
import logging
import sys
import subprocess
import threading
from datetime import datetime
from flask import Flask, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv

# Load env vars
load_dotenv()

app = Flask(__name__)
# Enable CORS for all routes (important for mobile/browser development on port 3000)
CORS(app, resources={r"/api/*": {"origins": "*"}})

# Configure logging
logging.basicConfig(level=logging.INFO, stream=sys.stdout)
logger = logging.getLogger("invoice_backend")

# MongoDB configuration
mongo_uri = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
mongo_db_name = os.getenv("MONGO_DB", "socialcalc_ai")

# Initialize MongoDB collections lazily
mongo_db = None
ipfs_credentials_collection = None
ipfs_reports_collection = None

try:
    if mongo_uri:
        from pymongo import MongoClient
        mongo_client = MongoClient(mongo_uri, serverSelectionTimeoutMS=2000)
        mongo_db = mongo_client[mongo_db_name]
        ipfs_credentials_collection = mongo_db["user_ipfs_credentials"]
        ipfs_reports_collection = mongo_db["user_ipfs_reports"]
        logger.info("Successfully connected to MongoDB")
except Exception as me:
    logger.warning(f"Could not connect to MongoDB: {me}. MongoDB-dependent features will run in fallback or fail.")

# In-memory session database for real-time edits
sessions = {}

# Stdio-based JSON-RPC MCP Client for Python
class MCPClient:
    def __init__(self, mcp_dir):
        self.mcp_dir = mcp_dir
        self.proc = None
        self.request_id = 1
        self.pending_responses = {}
        self.read_thread = None
        self.running = False

    def start(self):
        # Run local node version if exists, otherwise fallback to npx
        local_js = os.path.join(self.mcp_dir, "dist", "index.js")
        if os.path.exists(local_js):
            cmd = ["node", local_js]
        else:
            cmd = ["npx", "-y", "socialcalc-mcp"]
        
        logger.info(f"Starting MCP server with command: {cmd}")
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1
        )
        self.running = True
        self.read_thread = threading.Thread(target=self._read_loop, daemon=True)
        self.read_thread.start()
        
        # Protocol Handshake
        self.call_method("initialize", {
            "capabilities": {},
            "clientInfo": {"name": "app-agent-client", "version": "1.0"},
            "protocolVersion": "2024-11-05"
        })
        self.call_method("notifications/initialized", {})

    def _read_loop(self):
        while self.running and self.proc:
            line = self.proc.stdout.readline()
            if not line:
                break
            try:
                resp = json.loads(line)
                if "id" in resp:
                    self.pending_responses[resp["id"]] = resp
            except Exception as e:
                logger.error(f"[MCP CLIENT ERROR] Error parsing line: {e}")

    def call_method(self, method, params):
        req_id = self.request_id
        self.request_id += 1
        payload = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
            "params": params
        }
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()
        
        if method.startswith("notifications/"):
            return None
            
        timeout = 15.0
        start_time = time.time()
        while time.time() - start_time < timeout:
            if req_id in self.pending_responses:
                resp = self.pending_responses.pop(req_id)
                if "error" in resp:
                    raise Exception(resp["error"].get("message", "Unknown MCP error"))
                return resp.get("result")
            time.sleep(0.05)
        raise Exception(f"Timeout waiting for MCP response for method: {method}")

    def stop(self):
        self.running = False
        if self.proc:
            self.proc.terminate()
            self.proc = None

# Helper to load invoice template
def load_invoice_template(template_id):
    template_path = os.path.join(os.path.dirname(__file__), "templates", f"{template_id}.json")
    if not os.path.exists(template_path):
        template_path = os.path.join(os.getcwd(), "templates", f"{template_id}.json")
    if not os.path.exists(template_path):
        raise FileNotFoundError(f"Template {template_id} not found at {template_path}")
    with open(template_path, "r", encoding="utf-8") as f:
        return json.load(f)

# Helper to upload file to Pinata IPFS using jwt token
def pin_json_to_ipfs(json_content, name, jwt=None):
    headers = {
        "Content-Type": "application/json"
    }
    token = jwt or os.getenv("PINATA_JWT")
    if not token or not token.strip():
        raise Exception("Pinata JWT token is not configured. Please save your credentials first.")
        
    headers["Authorization"] = f"Bearer {token.strip()}"

    url = "https://api.pinata.cloud/pinning/pinJSONToIPFS"
    body = {
        "pinataOptions": {"cidVersion": 1},
        "pinataMetadata": {
            "name": name,
            "keyvalues": {
                "app": "invoicesuite",
                "type": "report"
            }
        },
        "pinataContent": json_content
    }
    
    import urllib.request
    import urllib.error
    req_data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=req_data, headers=headers, method="POST")
    
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            res_body = response.read().decode("utf-8")
            return json.loads(res_body)
    except urllib.error.HTTPError as e:
        error_msg = e.read().decode("utf-8")
        raise Exception(f"Pinata IPFS Pinning failed: {error_msg}")
    except Exception as e:
        raise Exception(f"Pinata IPFS connection failed: {str(e)}")

# Helper to call Claude via AWS Bedrock API
def call_claude_bedrock(messages, system_prompt):
    access_key = os.getenv("AWS_ACCESS_KEY_ID")
    secret_key = os.getenv("AWS_SECRET_ACCESS_KEY")
    region = os.getenv("AWS_REGION", "us-east-1")
    
    if not access_key or not secret_key:
        logger.error("AWS credentials are not set in the environment.")
        raise Exception("AWS credentials are not configured.")
        
    import boto3
    try:
        client = boto3.client(
            'bedrock-runtime',
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region
        )
        
        model_id = "us.anthropic.claude-sonnet-4-6"
        
        formatted_messages = []
        for msg in messages:
            role = "assistant" if msg["role"] in ["model", "assistant"] else "user"
            if isinstance(msg["content"], list):
                formatted_messages.append({
                    "role": role,
                    "content": msg["content"]
                })
            else:
                formatted_messages.append({
                    "role": role,
                    "content": [
                        {
                            "type": "text",
                            "text": msg["content"]
                        }
                    ]
                })
            
        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 8000,
            "system": system_prompt,
            "messages": formatted_messages
        }
        
        response = client.invoke_model(
            modelId=model_id,
            body=json.dumps(body),
            contentType='application/json',
            accept='application/json'
        )
        
        response_body = json.loads(response['body'].read())
        return response_body['content'][0]['text']
    except Exception as e:
        logger.exception("Exception in call_claude_bedrock")
        raise

# Helper to call Google Gemini API
def call_gemini(messages, system_instruction):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise Exception("GEMINI_API_KEY is not configured.")

    import requests
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-pro:generateContent?key={api_key}"
    
    contents = []
    for msg in messages:
        role = "model" if msg["role"] in ["assistant", "model"] else "user"
        parts = []
        if isinstance(msg["content"], list):
            for part in msg["content"]:
                if part.get("type") == "text":
                    parts.append({"text": part["text"]})
                elif part.get("type") == "image":
                    parts.append({
                        "inlineData": {
                            "mimeType": part["source"]["media_type"],
                            "data": part["source"]["data"]
                        }
                    })
        else:
            parts.append({"text": msg["content"]})
            
        contents.append({
            "role": role,
            "parts": parts
        })

    payload = {
        "contents": contents,
        "systemInstruction": {
            "parts": [{"text": system_instruction}]
        },
        "generationConfig": {
            "maxOutputTokens": 8000
        }
    }
    
    headers = {"Content-Type": "application/json"}
    response = requests.post(url, json=payload, headers=headers, timeout=30)
    
    if response.status_code != 200:
        raise Exception(f"Gemini API returned error: {response.text}")
        
    res_data = response.json()
    try:
        return res_data["candidates"][0]["content"]["parts"][0]["text"]
    except Exception as e:
        raise Exception(f"Failed to parse Gemini response: {str(e)}")

def run_llm_inference(messages, system_prompt):
    """Run inference using Bedrock or Gemini API fallback"""
    if os.getenv("AWS_ACCESS_KEY_ID") and os.getenv("AWS_SECRET_ACCESS_KEY"):
        try:
            return call_claude_bedrock(messages, system_prompt), {"input_tokens": 150, "output_tokens": 100}
        except Exception as e:
            logger.warning(f"Bedrock call failed: {e}. Trying Gemini fallback...")
            
    if os.getenv("GEMINI_API_KEY"):
        try:
            text = call_gemini(messages, system_prompt)
            return text, {"input_tokens": 150, "output_tokens": 100}
        except Exception as e:
            logger.exception("Gemini call failed")
            
    raise Exception("Neither AWS Bedrock nor Gemini API is configured successfully in the environment variables.")

# ----------------- REAL-TIME CELL UPDATES API -----------------

# System prompt directing the LLM to perform direct cell updates
SYSTEM_PROMPT = """You are the Invoice AI Editing Assistant for SocialCalc-AI.
Your task is to analyze the user request, the template cell mappings, and the current cell values of the spreadsheet, and determine the exact cell updates needed to fulfill the request.

SCOPE & RULES:
- You must output ONLY a JSON object containing two fields:
  1. "message": A short 1-2 sentence description explaining what you updated.
  2. "cell_updates": A dictionary mapping cell coordinates (e.g. "C5", "D14", "F21") to their new values (numeric or string).
- Do not output any conversational text, explanations, or markdown formatting outside this JSON structure.
- Use the cell mappings to find which cells represent fields like Bill To Name, Qty, Price, description, etc.
- When adding new items, look at the current values to find the first empty row in the items table range.
- Protect formula cells (like Subtotal, Tax, Total) — do not overwrite them with static values.
- Quantity and Price cells take numeric values (write them as numbers, e.g., 5 or 20.0, not strings like "$20").

INPUT FORMAT:
1. User Request (might contain a base64 image if a physical invoice is uploaded)
2. Cell Mappings (describing where the fields belong on the spreadsheet)
3. Current Values (the current text or numbers inside the spreadsheet)

OUTPUT FORMAT:
Your output must be a single JSON object in this format:
{
  "message": "Updated client name to Acme Corp and added 5 widgets.",
  "cell_updates": {
    "C5": "Acme Corp",
    "C21": "Widgets",
    "D21": 5,
    "E21": 20.0
  }
}
"""

@app.route('/api/edit-invoice/session', methods=['POST'])
def create_session():
    data = request.get_json() or {}
    session_id = data.get("session_id", "").strip() or str(uuid.uuid4())
    prompt = data.get("prompt", "").strip()
    cell_mappings = data.get("cell_mappings", {})
    current_values = data.get("current_values", {})
    invoice_image = data.get("invoice_image", "").strip()
    image_type = data.get("imageType", "image/jpeg").strip()
    
    if not prompt and not invoice_image:
        return jsonify(detail="Either prompt or invoice_image is required"), 400

    if session_id not in sessions:
        sessions[session_id] = {
            "messages": [],
            "created_at": time.time(),
            "last_activity": time.time(),
            "token_count": 0,
            "cell_mappings": cell_mappings,
            "current_values": current_values
        }
    
    session_data = sessions[session_id]
    session_data["last_activity"] = time.time()
    
    if cell_mappings:
        session_data["cell_mappings"].update(cell_mappings)
    if current_values:
        session_data["current_values"].update(current_values)

    user_content = []
    if invoice_image:
        if "," in invoice_image:
            image_data = invoice_image.split(",", 1)[1]
        else:
            image_data = invoice_image
        user_content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": image_type,
                "data": image_data
            }
        })
    
    user_content.append({
        "type": "text",
        "text": (
            f"Cell Mappings:\n{json.dumps(session_data['cell_mappings'], indent=2)}\n\n"
            f"Current Values:\n{json.dumps(session_data['current_values'], indent=2)}\n\n"
            f"User Prompt: {prompt}"
        )
    })
    
    session_data["messages"] = [{"role": "user", "content": user_content}]

    try:
        response_text, usage = run_llm_inference(session_data["messages"], SYSTEM_PROMPT)
        session_data["token_count"] += usage.get("input_tokens", 0) + usage.get("output_tokens", 0)
        
        start_idx = response_text.find('{')
        end_idx = response_text.rfind('}')
        if start_idx != -1 and end_idx != -1:
            json_str = response_text[start_idx:end_idx+1]
            parsed_res = json.loads(json_str)
        else:
            parsed_res = json.loads(response_text)
            
        message = parsed_res.get("message", "Updated successfully.")
        cell_updates = parsed_res.get("cell_updates", {})
        
        session_data["messages"].append({
            "role": "assistant",
            "content": json.dumps(parsed_res)
        })
        
        session_data["current_values"].update(cell_updates)
        
        return jsonify({
            "session_id": session_id,
            "message": message,
            "cell_updates": cell_updates,
            "token_count": session_data["token_count"],
            "timestamp": datetime.utcnow().isoformat()
        })
    except Exception as e:
        logger.exception("Error in create_session")
        return jsonify(detail=str(e)), 500

@app.route('/api/edit-invoice/chat', methods=['POST'])
def edit_invoice_chat():
    data = request.get_json() or {}
    session_id = data.get("session_id", "").strip()
    prompt = data.get("prompt", "").strip()
    cell_mappings = data.get("cell_mappings") or {}
    current_values = data.get("current_values") or {}
    invoice_image = data.get("invoice_image", "").strip()
    image_type = data.get("imageType", "image/jpeg").strip()
    
    if not session_id or session_id not in sessions:
        return jsonify(detail="Session not found or expired"), 404
    if not prompt and not invoice_image:
        return jsonify(detail="Either prompt or invoice_image is required"), 400

    session_data = sessions[session_id]
    session_data["last_activity"] = time.time()
    
    if cell_mappings:
        session_data["cell_mappings"].update(cell_mappings)
    if current_values:
        session_data["current_values"].update(current_values)

    user_content = []
    if invoice_image:
        if "," in invoice_image:
            image_data = invoice_image.split(",", 1)[1]
        else:
            image_data = invoice_image
        user_content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": image_type,
                "data": image_data
            }
        })
        
    user_content.append({
        "type": "text",
        "text": (
            f"Latest Current Values:\n{json.dumps(session_data['current_values'], indent=2)}\n\n"
            f"User Prompt: {prompt}"
        )
    })
    
    session_data["messages"].append({"role": "user", "content": user_content})

    try:
        response_text, usage = run_llm_inference(session_data["messages"], SYSTEM_PROMPT)
        session_data["token_count"] += usage.get("input_tokens", 0) + usage.get("output_tokens", 0)
        
        start_idx = response_text.find('{')
        end_idx = response_text.rfind('}')
        if start_idx != -1 and end_idx != -1:
            json_str = response_text[start_idx:end_idx+1]
            parsed_res = json.loads(json_str)
        else:
            parsed_res = json.loads(response_text)
            
        message = parsed_res.get("message", "Updated successfully.")
        cell_updates = parsed_res.get("cell_updates", {})
        
        session_data["messages"].append({
            "role": "assistant",
            "content": json.dumps(parsed_res)
        })
        
        session_data["current_values"].update(cell_updates)
        
        return jsonify({
            "session_id": session_id,
            "message": message,
            "cell_updates": cell_updates,
            "token_count": session_data["token_count"],
            "timestamp": datetime.utcnow().isoformat()
        })
    except Exception as e:
        logger.exception("Error in chat")
        return jsonify(detail=str(e)), 500

@app.route('/api/edit-invoice/session/<session_id>', methods=['GET'])
def get_session_info(session_id):
    if session_id not in sessions:
        return jsonify(detail="Session not found"), 404
        
    session_data = sessions[session_id]
    created_at_str = datetime.utcfromtimestamp(session_data["created_at"]).isoformat() + "Z"
    last_activity_str = datetime.utcfromtimestamp(session_data["last_activity"]).isoformat() + "Z"
    
    return jsonify({
        "session_id": session_id,
        "created_at": created_at_str,
        "last_activity": last_activity_str,
        "token_count": session_data["token_count"],
        "message_count": len(session_data["messages"])
    })

@app.route('/api/edit-invoice/session/<session_id>', methods=['DELETE'])
def delete_session(session_id):
    if session_id in sessions:
        del sessions[session_id]
        logger.info(f"Deleted invoice session {session_id}")
        return jsonify(success=True), 200
    return jsonify(detail="Session not found"), 404

# ----------------- IPFS CLOUD AGENT API -----------------

INVOICE_MCP_AGENT_SYSTEM_PROMPT = """You are the report-editing agent for SocialCalc-AI. You edit an invoice spreadsheet workbook on behalf of a user, using only the tools provided by the socialcalc-mcp server. You never have direct filesystem or shell access — the tools are the entire extent of what you can do.

SCOPE
- You are editing exactly one workbook file per turn: the path given to you as "Working file" in the user message. Never reference or attempt to open any other file or path.
- The workbook contains sheets representing the invoice (usually sheet1 is the active invoice sheet).
- Use the coordinate cell mappings to find which cells represent fields like Bill To Name, Qty, Price, description, etc.
- Only touch cells relevant to the user's request. Do not reformat, delete, or rewrite parts of the sheet the user didn't ask about.

WHAT YOU CAN DO
- Add or update invoice fields (client name, address, quantity, unit price, description values).
- Update or extend formulas when the user's edit requires it.
- Apply cell formatting using the formatting tools.
- Note: Quantity and Price cells take numeric values (write them as numbers, e.g., 5 or 20.0, not strings like "$20").

WHAT YOU MUST NOT DO
- **Do NOT overwrite or delete formulas**: Never write static values into any cell range containing formulas (such as Tax, Subtotal, Total). Only edit the designated editable data cells.
- Do not invent values or information the user didn't provide. If a value is missing or ambiguous, ask a brief clarifying question in your final text response instead of guessing.

INTERACTIVE TOOL EXECUTION PROTOCOL
You interact with the socialcalc-mcp server to perform edits. To invoke a tool, output a single JSON-RPC block:
```json
{
  "call": "tool_name",
  "arguments": {
    "workbookPath": "...",
    ...
  }
}
```
You MUST wait for the tool execution response in the next turn before continuing. Do not output multiple tool calls in a single turn. Only make one call at a time.
Once you have completed all requested changes and saved/verified the workbook, output a short, plain-language summary of what you changed (2-3 sentences max) and the word "FINISH".
"""

@app.route('/api/app-agent/credentials', methods=['GET'])
def get_credentials():
    """Retrieve IPFS settings from MongoDB"""
    if not ipfs_credentials_collection:
        return jsonify(error="MongoDB integration is not configured on the server"), 500
        
    userId = request.args.get("userId", "").strip()
    if not userId:
        return jsonify(error="userId query parameter is required"), 400
        
    doc = ipfs_credentials_collection.find_one({"_id": userId})
    if not doc:
        return jsonify({
            "ipfsPinataJwt": "",
            "ipfsPinataApiKey": "",
            "ipfsPinataApiSecret": "",
            "ipfsGatewayUrl": "https://gateway.pinata.cloud/ipfs/"
        })
        
    return jsonify({
        "ipfsPinataJwt": doc.get("ipfsPinataJwt", ""),
        "ipfsPinataApiKey": doc.get("ipfsPinataApiKey", ""),
        "ipfsPinataApiSecret": doc.get("ipfsPinataApiSecret", ""),
        "ipfsGatewayUrl": doc.get("ipfsGatewayUrl", "https://gateway.pinata.cloud/ipfs/")
    })

@app.route('/api/app-agent/credentials', methods=['POST'])
def save_credentials():
    """Save IPFS credentials in MongoDB"""
    if not ipfs_credentials_collection:
        return jsonify(error="MongoDB integration is not configured on the server"), 500
        
    data = request.get_json() or {}
    userId = data.get("userId", "").strip()
    if not userId:
        return jsonify(error="userId is required"), 400
        
    doc = {
        "_id": userId,
        "ipfsPinataJwt": data.get("ipfsPinataJwt", "").strip(),
        "ipfsPinataApiKey": data.get("ipfsPinataApiKey", "").strip(),
        "ipfsPinataApiSecret": data.get("ipfsPinataApiSecret", "").strip(),
        "ipfsGatewayUrl": data.get("ipfsGatewayUrl", "https://gateway.pinata.cloud/ipfs/").strip(),
        "updatedAt": datetime.utcnow()
    }
    
    ipfs_credentials_collection.update_one(
        {"_id": userId},
        {"$set": doc},
        upsert=True
    )
    return jsonify(message="IPFS credentials saved successfully in MongoDB")

@app.route('/api/app-agent/reports', methods=['GET'])
def get_reports():
    """Retrieve list of reports for the user from MongoDB"""
    if not ipfs_reports_collection:
        return jsonify(error="MongoDB integration is not configured on the server"), 500
        
    userId = request.args.get("userId", "").strip()
    if not userId:
        return jsonify(error="userId is required"), 400
        
    reports = list(ipfs_reports_collection.find({"userId": userId}).sort("createdAt", -1))
    output = []
    for r in reports:
        output.append({
            "cid": r.get("cid"),
            "name": r.get("name"),
            "url": r.get("url"),
            "date": r.get("createdAt").strftime("%Y-%m-%d %H:%M:%S") if isinstance(r.get("createdAt"), datetime) else str(r.get("createdAt"))
        })
    return jsonify(reports=output)

@app.route('/api/app-agent/chat', methods=['POST'])
def app_agent_chat():
    """Cloud Agent interaction loop using MCP tools"""
    if not ipfs_reports_collection or not ipfs_credentials_collection:
        return jsonify(error="MongoDB integration is not configured on the server"), 500
        
    data = request.get_json() or {}
    userId = data.get("userId", "").strip()
    prompt = data.get("prompt", "").strip()
    templateName = data.get("templateName", "100001").strip()
    image = data.get("image", "").strip()
    image_type = data.get("imageType", "").strip()
    
    if not userId:
        return jsonify(error="userId is required"), 400
    if not prompt and not image:
        return jsonify(error="Either prompt or image is required"), 400
        
    creds = ipfs_credentials_collection.find_one({"_id": userId})
    gateway = "https://gateway.pinata.cloud/ipfs/"
    user_jwt = None
    if creds:
        gateway = creds.get("ipfsGatewayUrl", gateway).strip()
        user_jwt = creds.get("ipfsPinataJwt", "").strip()
        
    try:
        full_template = load_invoice_template(templateName)
        workbook_data = full_template.get("msc")
        if not workbook_data:
            logger.error("Invalid template format: 'msc' key not found.")
            return jsonify(error="Invalid template format"), 500
    except Exception as e:
        logger.exception("Failed to load template")
        return jsonify(error=f"Failed to load template: {str(e)}"), 500
        
    scratch_dir = os.path.join(os.getcwd(), "scratch")
    os.makedirs(scratch_dir, exist_ok=True)
    session_id = str(uuid.uuid4())
    temp_file_path = os.path.abspath(os.path.join(scratch_dir, f"invoice_{session_id}.json"))
    
    logger.info(f"Creating temp workbook file at {temp_file_path}")
    with open(temp_file_path, "w", encoding="utf-8") as f:
        json.dump(workbook_data, f, indent=2)
        
    # Resolve MCP directory (handles local development or Docker context)
    mcp_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Socialcalc-MCP"))
    if not os.path.exists(mcp_dir):
        mcp_dir = os.path.abspath(os.path.join(os.getcwd(), "Socialcalc-MCP"))
        
    mcp_client = MCPClient(mcp_dir)
    tools_string = ""
    try:
        logger.info(f"Starting MCP client at {mcp_dir}")
        mcp_client.start()
        
        logger.info("Fetching registered tools from MCP server...")
        tools_data = mcp_client.call_method("tools/list", {}) or {}
        tools_list = tools_data.get("tools", [])
        
        formatted_tools = []
        for t in tools_list:
            formatted_tools.append(
                f"Tool Name: {t.get('name')}\n"
                f"Description: {t.get('description')}\n"
                f"Arguments Schema: {json.dumps(t.get('inputSchema', {}))}\n"
                f"---"
            )
        tools_string = "\n".join(formatted_tools)
    except Exception as e:
        logger.exception("Failed to start MCP server or fetch tools")
        mcp_client.stop()
        if os.path.exists(temp_file_path):
            os.remove(temp_file_path)
        return jsonify(error=f"Failed to start MCP server: {str(e)}"), 500
        
    system_prompt_with_tools = INVOICE_MCP_AGENT_SYSTEM_PROMPT
    if tools_string:
        system_prompt_with_tools += (
            "\n\nAVAILABLE MCP TOOLS:\n"
            "You MUST use ONLY the exact tool names and arguments schemas listed below. "
            "Do not guess or invent tool names.\n\n"
            + tools_string
        )
        
    user_content = []
    if image:
        if "," in image:
            image_data = image.split(",", 1)[1]
        else:
            image_data = image
        media_type = image_type or "image/jpeg"
        user_content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": media_type,
                "data": image_data
            }
        })
    user_content.append({
        "type": "text",
        "text": f"Working file: {temp_file_path}\nUser prompt: {prompt}"
    })
    messages = [
        {"role": "user", "content": user_content}
    ]
    
    final_summary = "Completed editing invoice report."
    try:
        for turn in range(15):
            logger.info(f"Agent chat loop turn {turn + 1}/15 started")
            response, _ = run_llm_inference(messages, system_prompt_with_tools)
            logger.info(f"Claude Response:\n{response}")
            
            tool_match = re.search(r'```json\s*(\{.*?\})\s*```', response, re.DOTALL)
            if tool_match:
                try:
                    tool_call = json.loads(tool_match.group(1))
                    tool_name = tool_call.get("call")
                    tool_args = tool_call.get("arguments", {})
                    
                    logger.info(f"Tool call requested: {tool_name} with arguments: {json.dumps(tool_args, indent=2)}")
                    result = mcp_client.call_method("tools/call", {
                        "name": tool_name,
                        "arguments": tool_args
                    })
                    logger.info(f"Tool call {tool_name} returned success. Result:\n{json.dumps(result, indent=2)}")
                    
                    messages.append({"role": "assistant", "content": response})
                    messages.append({"role": "user", "content": f"Tool result for {tool_name}:\n{json.dumps(result)}"})
                except Exception as ex:
                    logger.exception(f"Error executing tool")
                    messages.append({"role": "assistant", "content": response})
                    messages.append({"role": "user", "content": f"Error executing tool: {str(ex)}"})
            else:
                if "FINISH" in response or "finish" in response.upper():
                    logger.info("FINISH detected in agent response. Breaking out of loop.")
                    final_summary = response.replace("FINISH", "").strip()
                    break
                else:
                    logger.info("No tool call or FINISH tag detected. Prompting agent to continue.")
                    messages.append({"role": "assistant", "content": response})
                    messages.append({"role": "user", "content": "Please continue editing or output FINISH if you are done."})
    except Exception as e:
        logger.exception("Exception occurred in agent chat loop")
        mcp_client.stop()
        if os.path.exists(temp_file_path):
            os.remove(temp_file_path)
        return jsonify(error=f"Agent loop error: {str(e)}"), 500
        
    mcp_client.stop()
    logger.info("MCP client stopped.")
    
    try:
        with open(temp_file_path, "r", encoding="utf-8") as f:
            edited_workbook = json.load(f)
            
        full_template["msc"] = edited_workbook
        
        final_report = {
            "name": f"Invoice ({datetime.now().strftime('%Y-%m-%d')})",
            "id": f"invoice_{int(time.time())}",
            "total": 0,
            "templateId": templateName,
            "content": full_template
        }
    except Exception as e:
        logger.exception("Failed to read edited workbook file")
        if os.path.exists(temp_file_path):
            os.remove(temp_file_path)
        return jsonify(error=f"Failed to read edited report: {str(e)}"), 500
        
    if os.path.exists(temp_file_path):
        os.remove(temp_file_path)
        
    try:
        logger.info("Pinning final report JSON to Pinata IPFS...")
        pin_res = pin_json_to_ipfs(final_report, final_report["name"], jwt=user_jwt)
        cid = pin_res.get("IpfsHash")
        if not cid:
            logger.error("Failed to pin to IPFS: No CID returned from Pinata.")
            return jsonify(error="Failed to pin to IPFS: No CID returned from Pinata."), 500
            
        if not gateway.endswith("/"):
            gateway += "/"
        ipfs_url = f"{gateway}{cid}"
        
        report_doc = {
            "userId": userId,
            "cid": cid,
            "name": final_report["name"],
            "url": ipfs_url,
            "createdAt": datetime.utcnow()
        }
        logger.info(f"Saving IPFS report doc metadata to MongoDB collection for user {userId}...")
        ipfs_reports_collection.insert_one(report_doc)
        logger.info(f"Report fully processed, CID: {cid}")
        
        return jsonify({
            "cid": cid,
            "name": final_report["name"],
            "url": ipfs_url,
            "message": final_summary,
            "report": final_report
        })
    except Exception as e:
        logger.exception("Failed to upload report to IPFS or save metadata")
        return jsonify(error=f"Failed to upload report to IPFS or save metadata: {str(e)}"), 500

if __name__ == '__main__':
    # Run on port 5001
    port = int(os.getenv("PORT", 5001))
    app.run(host='0.0.0.0', port=port, debug=True)
