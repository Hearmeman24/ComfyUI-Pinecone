"""
ComfyUI Custom Node: Pinecone Prompt Upserter
Upserts prompts from ComfyUI workflows to Pinecone with OpenAI embeddings.
Features interactive approval for first-time prompts with image preview.
"""

import os
import re
import hashlib
import time
import numpy as np
from PIL import Image
from io import BytesIO
import base64
from aiohttp import web
from server import PromptServer
from openai import OpenAI
from pinecone import Pinecone


def sanitize_prompt(text: str) -> str:
    """
    Replace trigger words (Name01 pattern) with <trigger_word> placeholder.
    Example: 'Onyx01 in a selfie...' -> '<trigger_word> in a selfie...'
    """
    # Pattern to match Name01 format (capital letter followed by letters and 01)
    pattern = r'\b[A-Z][a-zA-Z]+01\b'
    
    # Replace with <trigger_word> placeholder
    sanitized = re.sub(pattern, '<trigger_word>', text)
    
    # Clean up any extra spaces
    sanitized = re.sub(r'\s+', ' ', sanitized).strip()
    
    return sanitized


def generate_prompt_hash(text: str) -> str:
    """Generate a unique hash for a prompt to prevent duplicates."""
    normalized = text.strip().lower()
    return hashlib.sha256(normalized.encode()).hexdigest()


def tensor_to_pil(image_tensor):
    """Convert ComfyUI image tensor to PIL Image."""
    # ComfyUI images are in format [batch, height, width, channels] with values 0-1
    if image_tensor is None:
        return None
    
    # Take first image from batch if batched
    if len(image_tensor.shape) == 4:
        image_tensor = image_tensor[0]
    
    # Convert to numpy and scale to 0-255
    image_np = (image_tensor.cpu().numpy() * 255).astype(np.uint8)
    
    # Convert to PIL Image
    return Image.fromarray(image_np)


class PineconePromptUpserter:
    """
    A ComfyUI node that upserts prompts to a Pinecone index with OpenAI embeddings.
    Features interactive approval for first-time prompts with button controls.
    """
    
    # Class-level variables for state management
    seen_prompts = set()  # Track prompts we've already made decisions about
    is_paused = True  # Pause flag for waiting on user input
    should_insert = False  # User's decision: insert or cancel
    current_image = None  # Store current image for preview
    
    def __init__(self):
        pass
    
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "prompt_text": ("STRING", {
                    "multiline": True,
                    "default": ""
                }),
                "model_name": ("STRING", {
                    "default": "comfyui"
                }),
                "index_name": ("STRING", {
                    "default": "prompts"
                }),
            },
            "optional": {
                "image": ("IMAGE",),
                "pinecone_api_key": ("STRING", {
                    "default": ""
                }),
                "openai_api_key": ("STRING", {
                    "default": ""
                }),
            }
        }
    
    RETURN_TYPES = ("STRING", "IMAGE",)
    RETURN_NAMES = ("status", "image",)
    FUNCTION = "upsert_prompt"
    CATEGORY = "prompt_management"
    OUTPUT_NODE = True
    
    def upsert_prompt(
        self,
        prompt_text: str,
        model_name: str,
        index_name: str,
        image=None,
        pinecone_api_key: str = "",
        openai_api_key: str = ""
    ):
        """
        Upsert a prompt to Pinecone with user approval.
        First-time prompts pause for approval; subsequent runs skip silently.
        Displays the generated image during approval process.
        
        Args:
            prompt_text: The prompt text to upsert
            model_name: The model name to store in metadata
            index_name: The Pinecone index name
            image: Optional image to display during approval
            pinecone_api_key: Optional Pinecone API key (falls back to env var)
            openai_api_key: Optional OpenAI API key (falls back to env var)
        
        Returns:
            A tuple containing (status message, image)
        """
        try:
            # Validate prompt text
            if not prompt_text or not prompt_text.strip():
                return ("ERROR: prompt_text is empty", image,)
            
            # Sanitize prompt text (replace Name01 patterns with <trigger_word>)
            sanitized_prompt = sanitize_prompt(prompt_text)
            
            # Generate prompt hash from sanitized prompt
            prompt_hash = generate_prompt_hash(sanitized_prompt)
            
            # Check if we've already seen this prompt
            if prompt_hash in PineconePromptUpserter.seen_prompts:
                # Silent skip - we've already made a decision about this prompt
                return (f"SKIPPED: Already processed (hash: {prompt_hash[:8]}...)", image,)
            
            # First time seeing this prompt - pause and wait for user decision
            PineconePromptUpserter.is_paused = True
            PineconePromptUpserter.should_insert = False
            
            # Store the image for preview display
            if image is not None:
                PineconePromptUpserter.current_image = tensor_to_pil(image)
            else:
                PineconePromptUpserter.current_image = None
            
            print(f"[Pinecone Upserter] New prompt detected (hash: {prompt_hash[:8]}...)")
            print(f"[Pinecone Upserter] Waiting for user approval...")
            
            # Notify frontend to display image preview
            PromptServer.instance.send_sync("pinecone_show_preview", {})
            
            # Wait for user to click a button
            while PineconePromptUpserter.is_paused:
                time.sleep(0.5)  # Sleep to prevent busy waiting
            
            # Mark this prompt as seen so we don't prompt again
            PineconePromptUpserter.seen_prompts.add(prompt_hash)
            
            # Check user's decision
            if not PineconePromptUpserter.should_insert:
                # User clicked "Cancel" - skip upsert but continue workflow
                print(f"[Pinecone Upserter] User canceled - skipping upsert")
                return (f"CANCELED: User skipped this prompt (hash: {prompt_hash[:8]}...)", image,)
            
            # User clicked "Insert to Index" - proceed with upsert
            print(f"[Pinecone Upserter] User approved - upserting to Pinecone")
            
            # Get API keys from env vars if not provided
            if not pinecone_api_key:
                pinecone_api_key = os.getenv("PINECONE_API_KEY")
            if not openai_api_key:
                openai_api_key = os.getenv("OPENAI_API_KEY")
            
            # Validate API keys
            if not pinecone_api_key:
                return ("ERROR: PINECONE_API_KEY not found in node input or environment variables", image,)
            if not openai_api_key:
                return ("ERROR: OPENAI_API_KEY not found in node input or environment variables", image,)
            
            # Initialize clients
            openai_client = OpenAI(api_key=openai_api_key)
            pc = Pinecone(api_key=pinecone_api_key)
            index = pc.Index(index_name)
            
            # Generate embedding from sanitized prompt
            response = openai_client.embeddings.create(
                model="text-embedding-3-large",
                input=[sanitized_prompt]
            )
            embedding = response.data[0].embedding
            
            # Prepare vector data
            vector_data = {
                'id': prompt_hash,
                'values': embedding,
                'metadata': {
                    'text': sanitized_prompt,
                    'model': model_name,
                    'prompt_hash': prompt_hash
                }
            }
            
            # Upsert to Pinecone
            index.upsert(vectors=[vector_data])
            
            return (f"SUCCESS: Prompt upserted (hash: {prompt_hash[:8]}...)", image,)
        
        except Exception as e:
            return (f"ERROR: {str(e)}", image,)


# HTTP routes for button controls
@PromptServer.instance.routes.get("/pinecone_insert")
async def pinecone_insert(request):
    """User clicked 'Insert to Index' - approve the upsert."""
    PineconePromptUpserter.should_insert = True
    PineconePromptUpserter.is_paused = False
    return web.Response(text="Prompt approved for insertion")


@PromptServer.instance.routes.get("/pinecone_cancel")
async def pinecone_cancel(request):
    """User clicked 'Cancel' - skip the upsert."""
    PineconePromptUpserter.should_insert = False
    PineconePromptUpserter.is_paused = False
    return web.Response(text="Prompt insertion canceled")


@PromptServer.instance.routes.get("/pinecone_preview_image")
async def pinecone_preview_image(request):
    """Serve the current preview image as base64."""
    if PineconePromptUpserter.current_image is None:
        return web.json_response({"image": None})
    
    # Convert PIL image to base64
    buffered = BytesIO()
    PineconePromptUpserter.current_image.save(buffered, format="PNG")
    img_str = base64.b64encode(buffered.getvalue()).decode()
    
    return web.json_response({"image": f"data:image/png;base64,{img_str}"})


# Node class mappings for ComfyUI
NODE_CLASS_MAPPINGS = {
    "PineconePromptUpserter": PineconePromptUpserter
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "PineconePromptUpserter": "Pinecone Prompt Upserter"
}
