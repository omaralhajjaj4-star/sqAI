# importing dependencies 
from langchain.chat_models import init_chat_model
from dotenv import load_dotenv

load_dotenv()

# LLM 1 object for routing and schema selection
# Cheap and light weight model
llm_1 = init_chat_model(
    model_provider="groq",
    model="llama-3.1-8b-instant",
    temperature=0, max_retries=2)

# Heavier duty model initiation for writing
# and execution of SQL queries 
# SQL writer and executer
llm_2 = init_chat_model(
    model_provider="groq",
    model="llama-3.3-70b-versatile",
    temperature=0, max_retries=2)
