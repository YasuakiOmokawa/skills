import json
import pathlib
import sys
import time

SPLIT = "残高が違う"
seen = []


def broken(mode, value):
    seen.append(value)
    if mode == "always breaks":
        return "no"
    if mode == "a seven or more breaks it" and value and max(value) >= 7:
        return "found %d" % max(value)
    if mode in ("logs beside the answers", "answers in two pieces") and value >= 7:
        return SPLIT
    if mode == "only the last number breaks it" and value == 1000000:
        return "found the last"
    if mode == "a falling range breaks it" and value["range"][0] > value["range"][1]:
        return "falls"
    if mode == "a space or a quote breaks it" and (" " in value or '"' in value):
        return "found %r" % value
    if mode == "more than forty letters break it" and len(value) > 40:
        return "%d letters" % len(value)
    if mode == "adds up what it has seen" and sum(seen) > 100:
        return "%d in all" % sum(seen)
    if mode == "crashes over forty" and value > 40:
        raise RuntimeError("cannot take %d" % value)
    if mode == "hangs over ninety" and value > 90:
        time.sleep(3600)
    if mode == "logs forever over ninety":
        while value > 90:
            print("trying again", flush=True)
            time.sleep(1)
    if mode == "quits after five hundred" and len(seen) > 500:
        sys.exit(0)
    return None


def reply(mode, request):
    key = "borken" if mode == "misspells the answer" else "broken"
    line = json.dumps({"id": request["id"], key: broken(mode, request["input"])}, ensure_ascii=False) + "\n"
    if mode == "logs beside the answers":
        print("ok")
        print(json.dumps({"id": 0, "broken": None}))
    if mode == "logs without ending the line" and request["input"] > 40:
        print("careful: ", end="")
    if mode == "answers in two pieces" and SPLIT in line:
        whole = line.encode()
        middle = whole.index(SPLIT.encode()) + 1
        sys.stdout.buffer.write(whole[:middle])
        sys.stdout.buffer.flush()
        time.sleep(0.05)
        sys.stdout.buffer.write(whole[middle:])
        sys.stdout.buffer.flush()
        return
    print(line, end="", flush=True)


def main():
    mode = sys.argv[1]
    if mode == "starts only once":
        lock = pathlib.Path(sys.argv[2])
        if lock.exists():
            sys.exit("already running")
        lock.touch()
        mode = sys.argv[3]
    for line in sys.stdin:
        reply(mode, json.loads(line))


main()
