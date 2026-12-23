package xpt

import "os"

func runDirectory() string { return os.Getenv("XPT_RUN_DIR") }
