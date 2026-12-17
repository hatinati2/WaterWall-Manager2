from __future__ import annotations

import unittest
from pathlib import Path


class ProductLanguageTests(unittest.TestCase):
    def test_application_code_is_english_only(self) -> None:
        root = Path(__file__).resolve().parents[2]
        scan_roots = (
            root / "backend" / "waterwall_manager2",
            root / "frontend" / "src",
            root / "frontend" / "index.html",
            root / "scripts",
        )
        forbidden = []
        for scan_root in scan_roots:
            files = [scan_root] if scan_root.is_file() else scan_root.rglob("*")
            for path in files:
                if not path.is_file() or path.suffix not in {".py", ".ts", ".tsx", ".css", ".html", ".d.ts", ".sh"}:
                    continue
                text = path.read_text(encoding="utf-8")
                if any("\u0600" <= character <= "\u06FF" for character in text):
                    forbidden.append(str(path.relative_to(root)))
        self.assertEqual(forbidden, [], f"Persian/Arabic text found in product source: {forbidden}")


if __name__ == "__main__":
    unittest.main()
