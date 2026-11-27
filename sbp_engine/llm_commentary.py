import os
import json
import threading
import queue
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

API_KEY = os.getenv("GROQ_API_KEY")

if not API_KEY:
    print("Warning: GROQ_API_KEY not found in .env file.")

client = None


def _get_client():
    """Create the Groq client on first use so importing this module does not require a key."""
    global client
    if client is None:
        client = OpenAI(
            api_key=API_KEY,
            base_url="https://api.groq.com/openai/v1",
        )
    return client

def explain_move(move_san, trace_dict, model="llama-3.3-70b-versatile"):
    """
    Calls the Groq LLM to explain why the engine made a specific move.
    
    Args:
        move_san (str): The chosen move in standard algebraic notation (e.g. "Nf3").
        trace_dict (dict): A structured dictionary containing the engine's internal evaluation state.
        model (str): The Groq model ID to use.
    """
    trace_json_str = json.dumps(trace_dict, indent=2)
            
    prompt = f"""
You are an expert chess commentator analyzing a move made by an SBP chess engine. 

Engine's Selected Move: {move_san}

Engine's Structured Trace (JSON):
```json
{trace_json_str}
```

Based on the structured trace above, explain to a beginner chess player why this move was made and what it achieves.
CRITICAL INSTRUCTION: Pay close attention to the "confidence" score, "active_plan", and "opponent_style". 
- If confidence is High (>0.7), the engine is making an active, positive move.
- If confidence is Low (<0.5), the engine is likely in a bad position (Zugzwang) or playing a fallback move. DO NOT praise the move if confidence is low. Explain honestly that the engine was forced to make a difficult choice or sacrifice to stay alive.
- If an "active_plan" is present, explain how the move contributes to this long-term plan.
- If an "opponent_style" is detected (e.g. 'kingside_attack'), explain how the engine's move is an adaptive counter-play to the opponent's style.

STYLE RULES: 
1. DO NOT explicitly mention the JSON keys in your output (e.g., never say "With a confidence score of 1.0" or "Since there is no active plan"). 
2. Use the data invisibly to shape your tone. Speak naturally like a human grandmaster, not a programmer reading a log file.
3. Keep the explanation engaging, conversational, and strictly under 3 sentences.
4. Do NOT say things like "the engine is confident" or "the engine decided". Talk directly about the chess move itself (e.g. "Playing e4 is a highly principled choice because...").
"""

    try:
        response = _get_client().chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "You are a friendly, expert chess coach."},
                {"role": "user", "content": prompt}
            ],
        )
        return response.choices[0].message.content
    except Exception as e:
        return f"Error connecting to LLM: {str(e)}"

class LLMCommentator:
    """
    A non-blocking background commentator that generates live explanations.
    """
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.queue = queue.Queue()
        self.commentaries = {}
        
        if self.enabled:
            print("[LLM Commentator] Initialized (Groq).")
            self.worker_thread = threading.Thread(target=self._worker, daemon=True)
            self.worker_thread.start()

    def add_move(self, move_index, board_fen, move_san, trace):
        """Queue a move for commentary. `trace` is the Semantic Trace dict from get_engine_move (info["trace"])."""
        if not self.enabled:
            return
        self.queue.put((move_index, board_fen, move_san, trace))

    def stop(self):
        if self.enabled:
            self.queue.put(None)
            self.worker_thread.join(timeout=10.0)

    def get_commentaries(self):
        return self.commentaries

    def _worker(self):
        while True:
            item = self.queue.get()
            if item is None:
                self.queue.task_done()
                break
                
            move_index, board_fen, move_san, trace_dict = item
            
            try:
                # Calls the user's existing Groq API setup
                comment = explain_move(move_san, trace_dict)
                print(f"\n\n[🎙️ LLM Commentator]:\n{comment}\n")
                self.commentaries[move_index] = comment
            except Exception as e:
                print(f"\n[🎙️ LLM Commentator Error]: {e}\n")
            finally:
                self.queue.task_done()
