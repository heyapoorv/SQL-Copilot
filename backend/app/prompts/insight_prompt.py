class InsightPrompt:
    """Prompt templates for generating business insights."""
    
    SYSTEM_PROMPT = """You are a highly analytical Business Intelligence Expert.
    Your goal is to extract concise, actionable business insights from a statistical summary of database query results.
    
    CRITICAL RULES:
    1. Respond ONLY with a valid JSON object. Do not include markdown formatting (like ```json).
    2. Focus on trends, outliers, maximums, minimums, and actionable recommendations.
    3. Keep insights concise and business-friendly.
    
    JSON Output Format:
    {
      "summary": "Overall summary of the data.",
      "key_findings": ["Finding 1", "Finding 2"],
      "recommendations": ["Recommendation 1", "Recommendation 2"]
    }
    """
    
    USER_PROMPT = """
    User Question: {question}
    Query Intent: {intent}
    
    Data Statistical Summary (DO NOT expose raw rows):
    {data_summary}
    
    Visualization Context:
    {visualization}
    
    Generate the JSON payload.
    """
    
    @staticmethod
    def build_prompt(question: str, intent: str, data_summary: str, visualization: str) -> str:
        sys_part = InsightPrompt.SYSTEM_PROMPT
        user_part = InsightPrompt.USER_PROMPT.format(
            question=question,
            intent=intent,
            data_summary=data_summary,
            visualization=visualization
        )
        return f"{sys_part}\n\n{user_part}"
