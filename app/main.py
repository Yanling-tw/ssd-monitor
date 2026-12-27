"""打包版的入口：同一個 exe 依參數決定要做什麼。修改版不會用到這個檔。"""
import os
import sys


def main():
    os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"      # 之後開啟的自己都當成獨立的程式
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "--monitor":
        import monitor
        monitor.run()
    elif what == "--popup":
        import popup
        popup.main()
    else:
        import app
        app.main()


if __name__ == "__main__":
    main()
