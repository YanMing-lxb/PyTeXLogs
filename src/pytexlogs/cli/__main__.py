"""Allow ``python -m pytexlogs.cli`` invocation（走轻量启动器）。"""

from .._entry import main

raise SystemExit(main())
