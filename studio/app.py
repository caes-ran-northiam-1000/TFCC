"""Desktop application startup and single-instance lifecycle."""
from .common import *  # noqa: F403
from .window import StudioWindow

def main() -> int:
    _app = QApplication.instance() or QApplication(sys.argv)
    try:
        from components.shared.hover_tips import install_hover_tips
        install_hover_tips(_app)
    except Exception:  # noqa: BLE001
        pass

    # Single instance: a second launch pings the running window and exits.
    # TFCC_SOCKET lets you run a second, independent instance alongside.
    _SOCKET = os.environ.get("TFCC_SOCKET", "tfcc-studio")
    _probe = QLocalSocket()
    _probe.connectToServer(_SOCKET)
    if _probe.waitForConnected(200):
        _probe.write(b"activate")
        _probe.flush()
        _probe.disconnectFromServer()
        return 0
    _probe.deleteLater()
    QLocalServer.removeServer(_SOCKET)   # clear a stale socket file
    _server = QLocalServer()
    _server.listen(_SOCKET)

    _win = StudioWindow()
    try:
        _win.prefs.restore_geometry(_win)
    except Exception:  # noqa: BLE001
        pass
    if not _win.frameGeometry().isValid() or _win.width() < 400:
        _win.resize(1440, 900)
    _win.show()

    # Pre-warm the VRIE WebEngine once the app has fully loaded, so the
    # Viewer tab opens instantly instead of spinning up Chromium on demand.
    def _warm_viewer() -> None:
        viewer = getattr(_win, "output_viewer", None)
        if viewer is not None:
            viewer._boot_engine()
    QTimer.singleShot(1500, _warm_viewer)

    def _activate_existing() -> None:
        while _server.hasPendingConnections():
            conn = _server.nextPendingConnection()
            conn.disconnectFromServer()
            conn.deleteLater()
        _win.showNormal()
        _win.raise_()
        _win.activateWindow()

    _server.newConnection.connect(_activate_existing)
    _rc = _app.exec()
    # QtWebEngine teardown segfaults inside QApplication's destructor on
    # Python 3.15/PySide6 — destroy web views while the app object is alive.
    try:
        from PySide6.QtWebEngineWidgets import QWebEngineView
        for w in list(_app.topLevelWidgets()):
            for v in w.findChildren(QWebEngineView):
                v.setPage(None)
                v.deleteLater()
        for v in list(_app.findChildren(QWebEngineView)):
            v.setPage(None)
            v.deleteLater()
        _app.processEvents()
    except Exception:  # noqa: BLE001
        pass
    return _rc

if __name__ == "__main__":
    raise SystemExit(main())
