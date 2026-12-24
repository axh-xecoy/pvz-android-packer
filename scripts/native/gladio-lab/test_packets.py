"""Exercise the generated sender with the stock server and a mock wake syscall."""
from pathlib import Path
import runpy
import subprocess
import tempfile

from prepare import prepare, work, client, server, here, replace

prepare()
suite = runpy.run_path(str(here.parent / "test-gladio-packets.py"))
prelude = replace(suite["PRELUDE"], "*head,*tail;", "*head,*tail,*status;")
header = (work / "ring-lab.h").read_text(encoding="utf8")
mock = """
static int notified;
#define syscall(...) (++notified)
"""
code = prelude + mock + header[header.index("enum {"):header.index("\n#else")] + "\n#endif\n"
code += suite["body"](client / "include/gladio.h", "gl_send")
code += suite["body"](server / "include/gladio.h", "gl_recv")
test = replace(suite["TEST"], "RingBuffer r={&head,&tail,",
               "atomic_uint flags=LAB_PAIR;\n    RingBuffer r={&head,&tail,&flags,")
test = replace(test, "assert(writes == (n ? 2 : 1));",
               "assert(writes == (contiguous ? 0 : (n ? 2 : 1)));")
code += test[:test.rindex("}")] + """
    head=0; tail=60;
    assert(!lab_pair(&r,1,src,8) && tail==60);
    head=tail=0;
    flags=LAB_PAIR|LAB_EVENT|LAB_BATCH|LAB_ARMED;
    assert(gl_send(&r,3,src,8) && !notified);
    lab_notify(&r,true);
    lab_notify(&r,true);
    assert(notified==1 && !(flags & LAB_ARMED));
    flags=LAB_PAIR|LAB_EVENT|LAB_ARMED;
    assert(gl_send(&r,4,src,8) && notified==2);
    flags=0;
    assert(!lab_pair(&r,4,src,8));
}
"""
with tempfile.TemporaryDirectory() as directory:
    source = Path(directory) / "test.c"
    exe = source.with_suffix(".exe")
    source.write_text(code, encoding="utf8")
    subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-Werror", "-I", str(server / "include"),
                    str(source), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
