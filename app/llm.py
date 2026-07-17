import os
from dotenv import load_dotenv
from google import genai  # <-- Updated import
from google.genai import types  # <-- Import types for structured schema
from sqlalchemy.orm import Session
from fastapi import HTTPException

from .models import DocumentNode, Selection, TestGenerationStore
from .schemas import LLMStructuredOutput

# Load environmental variables
load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise ValueError("GEMINI_API_KEY is not set in the environment or .env file.")

# Configure Gemini using the new Client object
client = genai.Client(api_key=GEMINI_API_KEY)

def generate_test_cases_for_selection(selection_id: str, db: Session) -> dict:
    # 1. Fetch the pinned selection and its associated text nodes
    selection = db.query(Selection).filter(Selection.id == selection_id).first()
    if not selection:
        raise HTTPException(status_code=404, detail="Selection set not found")

    if not selection.nodes:
        raise HTTPException(status_code=400, detail="Selection contains no document nodes")

    # 2. Reconstruct the raw specification text from the pinned nodes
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
        # Call Gemini requesting structured JSON using the new SDK syntax
        response = client.models.generate_content(
            model="gemini-3.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=LLMStructuredOutput,
                temperature=0.2,
            ),
        )

        # Parse the plain text JSON into a Python dict
        import json
        structured_data = json.loads(response.text)

    except Exception as e:
        raise HTTPException(
            status_code=502, 
            detail=f"Failed to obtain valid structured output from Gemini API: {str(e)}"
        )

    # 4. Persist the generated test cases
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