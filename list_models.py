# ============================================================================
# list_models.py  -  prints the AI models your Groq API key is allowed to use
# Use it to choose a valid MODEL name for agent.py.
# ============================================================================

# os lets us read environment variables (the keys loaded from .env).
import os
# load_dotenv reads the .env file and puts its lines into environment variables.
from dotenv import load_dotenv
# Groq is the (normal, non-async) client for talking to Groq's service.
from groq import Groq

# Load the .env file so GROQ_API_KEY becomes available.
load_dotenv()
# Create the Groq client using your API key from the environment.
client = Groq(api_key=os.getenv("GROQ_API_KEY"))
# Ask Groq for the list of models your key can use, and go through them one by one.
for m in client.models.list().data:
    # Print each model's name (for example: openai/gpt-oss-120b).
    print(m.id)
