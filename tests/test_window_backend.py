"""The backend the service runs on: it is picked as Gdk is imported, not in main()."""

import os
import subprocess
import sys
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "src"


class WindowBackendTest(unittest.TestCase):
    def test_the_service_runs_on_x11_where_a_window_knows_its_place(self):
        # Gdk opens the display as it is imported, so the backend has to be chosen before that:
        # setting it in main() left the service on Wayland, where no window place can be saved.
        environment = {key: value for key, value in os.environ.items() if key != "GDK_BACKEND"}
        script = (
            "import os, sys\n"
            f"sys.path.insert(0, {str(SOURCE)!r})\n"
            "import nemo_quick_preview\n"
            "display = nemo_quick_preview.Gdk.Display.get_default()\n"
            "print(os.environ.get('GDK_BACKEND'), display.__gtype__.name if display else 'none')\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", script], env=environment, capture_output=True, text=True, timeout=60
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        backend, display = result.stdout.split()
        self.assertEqual(backend, "x11,wayland")
        if os.environ.get("DISPLAY"):
            self.assertEqual(display, "GdkX11Display")


if __name__ == "__main__":
    unittest.main()
