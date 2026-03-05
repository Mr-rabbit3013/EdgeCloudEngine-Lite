import threading
import time


class Watchdog:
    def __init__(self, timeout=10):
        self.timeout = timeout
        self.last_call_time = time.time()
        self.timer = None
        self.running = False

    def start(self):
        if not self.running:
            self.running = True
            self._reset_timer()

    def stop(self):
        if self.running:
            self.running = False
            if self.timer:
                self.timer.cancel()
                self.timer = None

    def _reset_timer(self):
        if self.timer:
            self.timer.cancel()
        self.timer = threading.Timer(self.timeout, self._timeout_handler)
        self.timer.start()

    def _timeout_handler(self):
        if self.running:
            raise TimeoutError(f"No method call within {self.timeout} seconds")

    def keep_alive(self):
        self.last_call_time = time.time()
        self._reset_timer()

    def some_method(self):
        # 你的业务逻辑
        print("Method called")
        self.keep_alive()


if __name__ == "__main__":
    watchdog = Watchdog(timeout=10)
    watchdog.start()

    count = 0
    try:
        while True:
            # 模拟每隔 5 秒调用一次方法
            if count < 3:
                time.sleep(5)
                watchdog.some_method()
            else:
                time.sleep(1)

            count = count + 1
    except TimeoutError as e:
        print(e)
    finally:
        watchdog.stop()
