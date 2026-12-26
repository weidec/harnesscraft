"""HarnessCraft — a small, testable coding-agent harness you can read in one sitting."""
from .agent import Agent, AgentResult
from .models import ModelError, OpenAICompatibleModel, ScriptedModel
from .tools import ToolBox, ToolError

__all__ = ["Agent", "AgentResult", "ModelError", "OpenAICompatibleModel", "ScriptedModel", "ToolBox", "ToolError"]
__version__ = "0.1.0"

