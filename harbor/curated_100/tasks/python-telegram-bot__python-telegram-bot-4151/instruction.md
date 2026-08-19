# python-telegram-bot__python-telegram-bot-4151


[Type Hinting] _log function is not properly annotated
### Steps to Reproduce

1. Create a `test.py` like:
```
import asyncio
import telegram

bot = telegram.Bot(token="some-token")
async def send_msg():
    await bot.send_message(chat_id="channel-id", text="Hello World")  # Argument missing for parameter "self"

asyncio.run(send_msg())
```
2. Run
```
pyright test.py
```

You'll see:
```
test.py:6:11 - error: Argument missing for parameter "self" (reportGeneralTypeIssues)
```

Fix is described in pyright discussion, see https://github.com/microsoft/pyright/discussions/6669#discussioncomment-7781395

### Expected behaviour

Code is properly annotated so pyright doesn't throw any error.

### Actual behaviour

Pyright complains _Argument missing for parameter "self"_

### Operating System

Ubuntu 23.10

### Version of Python, python-telegram-bot & dependencies

```shell
python-telegram-bot 20.7
Bot API 6.9
Python 3.11.6 (main, Oct  8 2023, 05:06:43) [GCC 13.2.0]
```


### Relevant log output

_No response_

### Additional Context

_No response_
