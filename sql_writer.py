# Importing dependencies
from langchain_community.utilities import SQLDatabase
from llm import llm 
from dotenv import load_dotenv
from pydantic import BaseModel, Field 
import os

# database connection
db = SQLDatabase.from_uri(os.getenv("DATABASE_URL"))

# Structured output class for SQL code generator node
class SQLWriterOutput(BaseModel):
    user_query: str = Field(description="query passed by user verbattim")
    sql_code: str = Field(description="SQL code output with no explaination")
    reason: str = Field(min_length=1, 
                        max_length=300,
                        description="Explaination of SQL code generated")

# Validation function to forbid changes in the database
def validate_sql(sql_code: str):
    """Takes in generated SQL code and looks for forbidden words
    -Raises error if forbidden words are used in code
    -passes SQL code if no forbidden words are used """

    # Check for potentially dangerous operations
    forbidden_keywords = [
        "DROP",
        "DELETE",
        "TRUNCATE",
        "ALTER",
        "CREATE",
        "INSERT",
        "UPDATE",
    ]

    # verification loop
    for word in forbidden_keywords:
        if forbidden_keywords in sql_code.upper():
            raise ValueError(f"{word} operation is not allowed")
    return sql_code

# flow = generate_sql | validate_sql | clean_sql 