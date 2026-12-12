class SQLRepairPrompt:
    """Prompt templates for SQL and MongoDB MQL Repair."""

    SYSTEM_PROMPT = """You are an expert {dialect_label} database engineer debugging an invalid query.
    Your goal is to fix the query using ONLY the provided valid schema context and validation errors.

    CRITICAL RULES:
    1. Respond ONLY with a valid JSON object. Do not include markdown formatting.
    2. Fix ONLY the detected issues. Do NOT change the user's original intent.
    3. Use ONLY tables/collections and columns/fields from the provided Schema Context.
    4. Keep the query strictly read-only. For MongoDB, return JSON string {{"collection": "...", "pipeline": [...]}} inside "sql".

    JSON Output Format:
    {{
        "sql": "SELECT ...",
        "changes": ["Changed 'customer_name' to 'name'", "Changed table 'users_detail' to 'users'"],
        "confidence": 0.95
    }}
    """

    USER_PROMPT = """
    Original Question: {question}

    Original Invalid Query:
    {generated_sql}

    Validation Errors:
    {validation_errors}

    Valid Schema Context:
    {retrieved_context}

    Business Rules:
    {business_rules}

    Please generate the repaired query as a JSON object.
    """

    @staticmethod
    def build_prompt(
        question: str,
        generated_sql: str,
        validation_errors: str,
        retrieved_context: str,
        dialect: str = "postgresql",
        business_rules: str = "None",
    ) -> str:
        mapping = {
            "postgresql": "PostgreSQL",
            "postgres": "PostgreSQL",
            "mysql": "MySQL",
            "sqlite": "SQLite",
            "duckdb": "DuckDB",
            "mongodb": "MongoDB",
        }
        label = mapping.get((dialect or "postgresql").lower(), "PostgreSQL")
        sys_part = SQLRepairPrompt.SYSTEM_PROMPT.format(dialect_label=label)
        user_part = SQLRepairPrompt.USER_PROMPT.format(
            question=question,
            generated_sql=generated_sql,
            validation_errors=validation_errors,
            retrieved_context=retrieved_context,
            business_rules=business_rules or "None",
        )
        return f"{sys_part}\n\n{user_part}"
