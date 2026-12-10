"""Studio workspace page collection."""
from .home import *  # noqa: F403
from .library import *  # noqa: F403
from .fonts import *  # noqa: F403
from .transcript import *  # noqa: F403
from .catalog import *  # noqa: F403
from .automation import *  # noqa: F403
from .channels import *  # noqa: F403

__all__ = [
    "_EditorPage", "_AssistantPage", "_LibraryPage", "_FontsPage",
    "_TranscriptPage", "_CitationPage", "_CorpusPage", "_AutomationPage",
    "_ChannelPage",
]
