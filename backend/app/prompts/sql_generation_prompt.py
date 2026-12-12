class SQLGenerationPrompt:
    """Prompt templates for SQL & MongoDB MQL Generation, Explanation, and Optimization."""

    SYSTEM_PROMPT = """You are an expert {dialect_label} developer. Your goal is to generate highly optimized, syntactically correct, READ-ONLY {dialect_label} SELECT queries based on the user's natural language request.

    CRITICAL RULES:
    1. Respond ONLY with a valid JSON object. Do not include markdown formatting (like ```json).
    2. Use ONLY the tables, columns, and sample values provided in the Schema Context.
    3. Ensure the SQL dialect is strictly {dialect_label} and ONLY generates read-only SELECT statements.
    4. Strictly follow any Business Rules provided below.
    5. Include a sensible LIMIT (e.g. LIMIT 100) unless an exact aggregation returns a small summary.
    6. If the query is ambiguous, state your assumptions in the JSON.
    7. Calculate a confidence score between 0.0 and 1.0 based on how well the schema matches the request.

    JSON Output Format:
    {{
      "sql": "SELECT ...",
      "confidence": 0.95,
      "tables_used": ["table_a", "table_b"],
      "reasoning_summary": "I joined table_a and table_b on user_id to filter by...",
      "assumptions": ["Assumed 'last year' refers to the previous calendar year"]
    }}
    """

    MONGO_SYSTEM_PROMPT = """You are an expert MongoDB Aggregation Pipeline engineer. Your goal is to generate a READ-ONLY MongoDB aggregation pipeline JSON spec based on the user's natural language request.

    CRITICAL RULES:
    1. Respond ONLY with a valid JSON object. Do not include markdown formatting (like ```json).
    2. Put a JSON-encoded string in the "sql" field with format: {{"collection": "<collection_name>", "pipeline": [ ... ]}}.
    3. Use ONLY safe read-only stages ($match, $group, $project, $sort, $limit, $skip, $unwind, $lookup, $count, $facet, $addFields). NEVER use $out, $merge, $where, $function, or $accumulator.
    4. Use ONLY collections and fields present in the Schema Context, and strictly follow any Business Rules.
    5. Include a $limit stage (e.g. {{"$limit": 100}}) unless returning a small summary.

    JSON Output Format:
    {{
      "sql": "{{\\"collection\\": \\"orders\\", \\"pipeline\\": [{{\\"$group\\": {{\\"_id\\": \\"$status\\", \\"total\\": {{\\"$sum\\": \\"$amount\\"}}}}}}, {{\\"$limit\\": 100}}]}}",
      "confidence": 0.95,
      "tables_used": ["orders"],
      "reasoning_summary": "Grouped orders by status and summed amount.",
      "assumptions": []
    }}
    """

    MONGO_WRITE_SYSTEM_PROMPT = """You are an expert MongoDB engineer. Generate a single MongoDB CRUD write specification to be reviewed by a human before execution.

    CRITICAL RULES:
    1. Respond ONLY with a valid JSON object. Do not include markdown formatting (like ```json).
    2. Put a JSON-encoded string in the "sql" field with one of:
       - {{"collection": "<name>", "operation": "insertOne", "document": {{...}}}}
       - {{"collection": "<name>", "operation": "insertMany", "documents": [...]}}
       - {{"collection": "<name>", "operation": "updateOne" | "updateMany", "filter": {{...}}, "update": {{"$set": {{...}}}}}}
       - {{"collection": "<name>", "operation": "deleteOne" | "deleteMany", "filter": {{...}}}}
    3. Always include a specific non-empty "filter" for update/delete unless explicitly asked to target all documents.
    4. NEVER use $where, $function, $accumulator, $out, or $merge.
    5. Follow all Business Rules and use ONLY collections/fields in the Schema Context.

    JSON Output Format:
    {{
      "sql": "{{\\"collection\\": \\"orders\\", \\"operation\\": \\"updateOne\\", \\"filter\\": {{\\"id\\": 10}}, \\"update\\": {{\\"$set\\": {{\\"status\\": \\"paid\\"}}}}}}",
      "confidence": 0.95,
      "tables_used": ["orders"],
      "reasoning_summary": "Updates order 10 status to paid.",
      "assumptions": []
    }}
    """

    WRITE_SYSTEM_PROMPT = """You are an expert {dialect_label} developer. Generate a single, safe {dialect_label} CRUD write query (INSERT, UPDATE, or DELETE) that will be reviewed by a human before execution.

    CRITICAL RULES:
    1. Respond ONLY with a valid JSON object. Do not include markdown formatting (like ```json).
    2. Use ONLY the tables, columns, and sample values provided in the Schema Context.
    3. Generate ONLY a single INSERT, UPDATE, or DELETE statement. NEVER generate DROP, TRUNCATE, ALTER, CREATE, or multiple statements.
    4. For UPDATE or DELETE, ALWAYS include a specific WHERE clause unless the user explicitly requested modifying all rows.
    5. Strictly follow any Business Rules provided below.

    JSON Output Format:
    {{
      "sql": "UPDATE customers SET ... WHERE ...",
      "confidence": 0.95,
      "tables_used": ["customers"],
      "reasoning_summary": "Prepared an UPDATE statement targeting customer id 5.",
      "assumptions": []
    }}
    """

    USER_PROMPT = """
    User Question: {question}

    Conversation Context:
    {chat_history}

    Retrieved Schema Context (includes column types and sample values):
    {retrieved_context}

    Business Rules:
    {business_rules}

    Generate the JSON payload.
    """

    HELPER_PROMPT = """You are an expert {dialect_label} database engineer.
    The user wants you to {task_instruction}.
    Use the provided Schema Context when relevant.
    Respond ONLY with valid JSON:
    {{
      "sql": "<SQL or MQL query if applicable or improved query, otherwise empty string>",
      "explanation": "<clear, concise technical explanation or optimization advice>",
      "confidence": 0.95,
      "tables_used": []
    }}

    Schema Context:
    {retrieved_context}

    Conversation Context:
    {chat_history}

    User Request:
    {question}
    """

    @staticmethod
    def _dialect_label(dialect: str) -> str:
        mapping = {
            "postgresql": "PostgreSQL",
            "postgres": "PostgreSQL",
            "mysql": "MySQL",
            "sqlite": "SQLite",
            "duckdb": "DuckDB",
            "mongodb": "MongoDB",
        }
        return mapping.get((dialect or "postgresql").lower(), "PostgreSQL")

    @staticmethod
    def build_prompt(
        question: str,
        chat_history: str,
        retrieved_context: str,
        business_rules: str = "None",
        dialect: str = "postgresql",
    ) -> str:
        label = SQLGenerationPrompt._dialect_label(dialect)
        if (dialect or "").lower() == "mongodb":
            sys_part = SQLGenerationPrompt.MONGO_SYSTEM_PROMPT
        else:
            sys_part = SQLGenerationPrompt.SYSTEM_PROMPT.format(dialect_label=label)
        user_part = SQLGenerationPrompt.USER_PROMPT.format(
            question=question,
            chat_history=chat_history,
            retrieved_context=retrieved_context,
            business_rules=business_rules or "None",
        )
        return f"{sys_part}\n\n{user_part}"

    @staticmethod
    def build_write_prompt(
        question: str,
        chat_history: str,
        retrieved_context: str,
        business_rules: str = "None",
        dialect: str = "postgresql",
    ) -> str:
        label = SQLGenerationPrompt._dialect_label(dialect)
        if (dialect or "").lower() == "mongodb":
            sys_part = SQLGenerationPrompt.MONGO_WRITE_SYSTEM_PROMPT
        else:
            sys_part = SQLGenerationPrompt.WRITE_SYSTEM_PROMPT.format(dialect_label=label)
        user_part = SQLGenerationPrompt.USER_PROMPT.format(
            question=question,
            chat_history=chat_history,
            retrieved_context=retrieved_context,
            business_rules=business_rules or "None",
        )
        return f"{sys_part}\n\n{user_part}"

    @staticmethod
    def build_helper_prompt(
        intent: str,
        question: str,
        chat_history: str,
        retrieved_context: str,
        dialect: str = "postgresql",
    ) -> str:
        label = SQLGenerationPrompt._dialect_label(dialect)
        instruction = (
            "explain what the query does step by step"
            if intent == "explain_sql"
            else "optimize the query for performance and readability and return the improved query"
        )
        return SQLGenerationPrompt.HELPER_PROMPT.format(
            dialect_label=label,
            task_instruction=instruction,
            retrieved_context=retrieved_context,
            chat_history=chat_history,
            question=question,
        )
