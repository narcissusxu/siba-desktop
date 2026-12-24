"""Small, dependency-free motion helpers shared by pages and dialogs.

Qt already drives the page-transition veil and the settings preview.  This
module adds the two gentler, local transitions used inside an already-open
page:

* :class:`SnapshotCrossfade` keeps a raster of the outgoing detail pane on
  top while the real content underneath has already been rebuilt.  The new
  member dossier is therefore visible from frame one and the old one softly
  dissolves into it.  Because the model/view update stays synchronous, rapid
  clicks and accessibility queries never see a half-updated page.

Motion is intentionally opt-out: the application publishes the user's
``motion`` preference as ``QApplication.sibaMotion``.  When that switch is
off every helper becomes a transparent no-op.
"""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QObject, QPropertyAnimation, Qt
from PySide6.QtWidgets import QApplication, QGraphicsOpacityEffect, QLabel, QWidget


def motion_enabled() -> bool:
    """Return the live application preference (enabled for standalone widgets)."""
    app = QApplication.instance()
    if app is None:
        return True
    value = app.property("sibaMotion")
    return True if value is None else bool(value)


class SnapshotCrossfade(QObject):
    """Softly dissolve the previous content of ``target`` into its new content."""

    DEFAULT_DURATION = 240

    def __init__(self, target: QWidget, duration: int = DEFAULT_DURATION):
        super().__init__(target)
        self.target = target
        self.duration = int(duration)
        self._overlay: QLabel | None = None
        self._animation: QPropertyAnimation | None = None
        self._effect: QGraphicsOpacityEffect | None = None

    @property
    def animating(self) -> bool:
        return self._animation is not None

    def capture(self):
        """Grab what is currently visible, or ``None`` when motion is off."""
        if not motion_enabled() or not self.target.isVisible():
            return None
        pixmap = self.target.grab()
        return None if pixmap.isNull() else pixmap

    def reveal(self, old_frame) -> bool:
        """Fade ``old_frame`` out above freshly rendered target content."""
        self.clear()
        if old_frame is None or not motion_enabled() or not self.target.isVisible():
            return False
        overlay = QLabel(self.target)
        overlay.setObjectName("TransitionSnapshot")
        overlay.setStyleSheet("background: transparent; border: none;")
        overlay.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        overlay.setAlignment(Qt.AlignCenter)
        overlay.setPixmap(old_frame)
        overlay.setGeometry(self.target.rect())
        effect = QGraphicsOpacityEffect(overlay)
        effect.setOpacity(1.0)
        overlay.setGraphicsEffect(effect)
        overlay.show()
        overlay.raise_()
        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(self.duration)
        animation.setStartValue(1.0)
        animation.setEndValue(0.0)
        animation.setEasingCurve(QEasingCurve.InOutQuad)
        animation.finished.connect(lambda ov=overlay, an=animation: self._finish(ov, an))
        self._overlay, self._animation, self._effect = overlay, animation, effect
        animation.start()
        return True

    def _finish(self, overlay: QLabel, animation: QPropertyAnimation):
        if overlay is not self._overlay or animation is not self._animation:
            return
        self._overlay = None
        self._animation = None
        self._effect = None
        overlay.hide()
        overlay.deleteLater()

    def clear(self):
        """Stop an in-flight dissolve (used before superseding or rebuilding)."""
        animation, overlay = self._animation, self._overlay
        self._animation = self._overlay = self._effect = None
        if animation is not None:
            animation.stop()
            animation.deleteLater()
        if overlay is not None:
            overlay.hide()
            overlay.deleteLater()
