"""Pipeline d'entrée « prompt » : texte -> MusicParams (LLM local Ollama, repli heuristique)."""
from .interpreter import Interpretation, PromptInterpreter

__all__ = ["Interpretation", "PromptInterpreter"]
