"""Stage 300 aggregator: calendar, screens, models and robustness."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from test_ai_provider import TestOpenCodeProvider
from test_calendar_logic import TestCalendarLogic
from test_models import TestAssignmentModel
from test_serializers import TestSerializers
from test_tui_screens import (
    TestAppErrorHandling,
    TestAssignmentDetailScreen,
    TestCalendarScreen,
    TestCompletionScreen,
    TestLoadingScreen,
    TestPipelineBootstrap,
    TestSuspendCurses,
    TestUploadScreen,
)
from test_tui_widgets import TestWidgets

__all__ = [
    "TestOpenCodeProvider",
    "TestCalendarLogic",
    "TestAssignmentModel",
    "TestSerializers",
    "TestAppErrorHandling",
    "TestAssignmentDetailScreen",
    "TestCalendarScreen",
    "TestCompletionScreen",
    "TestLoadingScreen",
    "TestUploadScreen",
    "TestPipelineBootstrap",
    "TestSuspendCurses",
    "TestWidgets",
]

if __name__ == "__main__":
    unittest.main()
