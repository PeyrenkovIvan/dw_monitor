import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

def setup_logging(app_log_path: str, alerts_log_path: str, level: str = "INFO"):
    Path(app_log_path).parent.mkdir(parents=True, exist_ok=True)
    Path(alerts_log_path).parent.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Console
    ch = logging.StreamHandler()
    ch.setLevel(root.level)
    ch.setFormatter(logging.Formatter("[%(asctime)s] %(levelname)s %(name)s: %(message)s",
                                      datefmt="%H:%M:%S"))
    root.addHandler(ch)

    # App file
    fh = RotatingFileHandler(app_log_path, maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    fh.setLevel(root.level)
    fh.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s"))
    root.addHandler(fh)

    # Alerts logger (separate file)
    alerts_logger = logging.getLogger("alerts")
    ah = RotatingFileHandler(alerts_log_path, maxBytes=5_000_000, backupCount=5, encoding="utf-8")
    ah.setLevel(logging.INFO)
    ah.setFormatter(logging.Formatter("%(asctime)s | %(message)s"))
    alerts_logger.addHandler(ah)
    alerts_logger.propagate = False

    logging.getLogger(__name__).info("Logging initialized")
    return alerts_logger
