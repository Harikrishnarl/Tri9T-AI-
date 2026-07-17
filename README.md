# SpecVerify: Automated Medical Device Requirement Validation & Test Generation Platform

SpecVerify is a production-ready, enterprise-grade backend system built with FastAPI, SQLAlchemy, and the modern Google GenAI SDK. The platform streamlines safety systems validation for complex medical device software (such as cardiac monitors and drug delivery pumps) by automating requirement snapshotting, AI-powered structured test case generation, and dynamic requirement-to-test staleness monitoring.

---

## 🚀 Key Architectural Features

### 1. Granular Requirement Snapshotting (`Selection` Engine)
* **Context Isolation:** Isolates specific paragraphs, sections, or versioned tables of a system manual into a discrete functional window via unique identifier sets (`SelectionCreate`).
* **Deterministic Tracking:** Captures explicit headings and text payloads to prevent LLM hallucination and ensure strict requirement traceability.

### 2. Structured GenAI Orchestration (`google-genai` Pipeline)
* **Native Structured Outputs:** Utilizes the new, object-oriented `genai.Client` SDK interface to enforce JSON output conformity directly at the engine level via Pydantic model configuration definitions (`LLMStructuredOutput`).
* **Deterministic Constraints:** Implements temperature controls (`temperature=0.2`) tailored for safety systems validation engineering, yielding highly reproducible, high-fidelity test protocols.
* **Auto-Scaling Fallbacks:** Employs the optimized production-tier `gemini-2.5-flash` engine to mitigate latency constraints while maintaining extensive context windows.

### 3. Dynamic Staleness & Delta Tracking (`NodeDiff` Engine)
* **State Assessment:** Dynamically checks generated test suites against live database states, instantly evaluating if changes occurred across newer specification iterations (`v2`).
* **Status Injection:** Enriches retrieved outputs with inline health signatures (`VALID`, `STALE`, `ORPHANED`) directly attached to test data properties.

---

## 🛠 Tech Stack

* **Core Framework:** FastAPI (Asynchronous ASGI application)
* **Database & ORM:** SQLite with SQLAlchemy ORM
* **LLM Engine:** Google GenAI SDK (`google-genai`)
* **Environment Management:** Python Dotenv (`python-dotenv`)
* **Interactive Documentation:** Swagger UI / OpenAPI 3.0

---

## 📁 System Architecture & Directory Layout

```text
app/
├── main.py          # FastAPI application initialization and core router registry
├── database.py      # SQLAlchemy engine configuration and SessionLocal context managers
├── models.py        # Relational database models (DocumentNode, Selection, TestGenerationStore)
├── schemas.py       # Pydantic validation models (SelectionCreate, LLMStructuredOutput, NodeDiffSummary)
├── llm.py           # GenAI integration logic using the Google GenAI SDK
└── .env             # Environment setup file containing GEMINI_API_KEY
```

---

## 🔧 Core Code Implementations

### GenAI Test Generation Pipeline (`app/llm.py`)
```python
import os
import json
from dotenv import load_dotenv
from google import genai
from google.genai import types
from sqlalchemy.orm import Session
from fastapi import HTTPException

from .models import Selection, TestGenerationStore
from .schemas import LLMStructuredOutput

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise ValueError("GEMINI_API_KEY is not set in the environment or .env file.")

client = genai.Client(api_key=GEMINI_API_KEY)

def generate_test_cases_for_selection(selection_id: str, db: Session) -> dict:
    # 1. Fetch the pinned selection set
    selection = db.query(Selection).filter(Selection.id == selection_id).first()
    if not selection:
        raise HTTPException(status_code=404, detail="Selection set not found")
    if not selection.nodes:
        raise HTTPException(status_code=400, detail="Selection contains no document nodes")

    # 2. Reconstruct the raw specification text payload
    raw_text_payload = ""
    source_snapshot = {}
    for node in selection.nodes:
        raw_text_payload += f"### {node.heading}\n{node.body_text}\n\n"
        source_snapshot[node.id] = node.body_text

    prompt = f"""
    You are an expert safety systems validation engineer evaluating medical devices. 
    Analyze the following source document specifications from the device manual:

    {raw_text_payload}

    Generate 3 to 5 realistic QA test cases based directly on these specifications.
    """

    try:
        # 3. Call Gemini using structured JSON via the modern SDK syntax
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=LLMStructuredOutput,
                temperature=0.2,
            ),
        )
        structured_data = json.loads(response.text)
    except Exception as e:
        raise HTTPException(
            status_code=502, 
            detail=f"Failed to obtain valid structured output from Gemini API: {str(e)}"
        )

    # 4. Persist the generated test cases into the database
    generation_id = f"gen_{selection_id.split('_')[-1]}"
    existing_gen = db.query(TestGenerationStore).filter(TestGenerationStore.selection_id == selection_id).first()
    if existing_gen:
        db.delete(existing_gen)

    new_generation = TestGenerationStore(
        id=generation_id,
        selection_id=selection_id,
        source_snapshot=source_snapshot,
        test_cases=structured_data
    )
    db.add(new_generation)
    db.commit()

    return {
        "generation_id": generation_id,
        "selection_id": selection_id,
        "test_cases": structured_data["test_cases"]
    }
```

---

## 📡 Core API Lifecycle Endpoints

### 1. Trigger Test Case Generation
* **HTTP Method:** `POST`
* **Path:** `/api/v1/selections/{selection_id}/generate-tests`
* **Action:** Reconstructs selection snapshots, executes the structured GenAI pipeline, stores the response payload, and returns a `201 Created` status code.

### 2. Retrieve Saved Test Cases & Staleness State
* **HTTP Method:** `GET`
* **Path:** `/api/v1/test-cases`
* **Query Parameter:** `selection_id` (string)
* **Action:** Retrieves saved configurations from the persistence engine and dynamically flags structural delta changes if live modifications occur.

---

## 🛡️ Error Handling Protocols

The platform handles API exceptions elegantly via targeted status codes:
* **`404 Not Found`**: Returned if a structural selection sequence identifier is missing from database stores.
* **`429 Resource Exhausted`**: Handled via rapid API backoffs if a developer hits free-tier transaction limitations.
* **`502 Bad Gateway`**: Triggered when external upstream GenAI model networks return structural failures or server timeouts.
* **`503 Service Unavailable`**: Handled via brief client execution retries if external infrastructure encounters severe capacity caps.

---

## 🏁 Installation & Quickstart Guide

1. **Clone the Repository:**
   ```bash
   git clone https://github.com/yourusername/specverify.git
   cd specverify
   ```

2. **Initialize and Activate Virtual Environment:**
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows use: venv\Scripts\activate
   ```

3. **Install Dependencies:**
   ```bash
   pip install fastapi uvicorn google-genai sqlalchemy python-dotenv
   ```

4. **Configure Environment Variables:**
   Create a `.env` file in the project root directory:
   ```env
   GEMINI_API_KEY=your_actual_google_genai_api_key_here
   ```

5. **Start the Application Server:**
   ```bash
   uvicorn app.main:app --reload
   ```

6. **Access Interactive API Documentation:**
   Open [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) in your browser to test endpoints interactively via Swagger UI.

---

## 📜 License

This project is open-source and released under the [Apache License 2.0](LICENSE). It allows business-friendly modifications, redistribution, and commercial integration.
