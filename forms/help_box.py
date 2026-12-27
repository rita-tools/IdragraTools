"""Shared styling for explanatory notes in dialogs."""

def style_help_box(label):
    label.setWordWrap(True)
    label.setStyleSheet("""
        QLabel {
            background-color: palette(alternate-base);
            border: 1px solid palette(mid);
            border-radius: 3px;
            padding: 8px;
        }
    """)
