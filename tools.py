from llm import llm_2
import time

for i in range(5):
    start = time.time()
    try:
        result = llm_2.invoke("hi")
        print(f"Call {i}: succeeded in {time.time()-start:.1f}s")
    except Exception as e:
        print(f"Call {i}: failed after {time.time()-start:.1f}s — {type(e).__name__}: {e}")