"""Install the optional scene consumer into a disposable Gladio source copy."""
import argparse
import re
from pathlib import Path


def install(root: Path, app_id: str):
    lab = Path(__file__).resolve().parent
    original = lab.parents[2] / 'winlator/app/src/main/cpp/gladiorenderer'
    if any((root / rel).samefile(original / rel)
           for rel in ('src/request_handler.c', 'CMakeLists.txt')):
        raise ValueError('Use an isolated Android project copy')
    if not re.fullmatch(r'[A-Za-z]\w*(?:\.[A-Za-z]\w*)+', app_id, re.ASCII):
        raise ValueError('Expected an Android test application ID')
    path = root / 'src/request_handler.c'
    cmake = root / 'CMakeLists.txt'
    code = path.read_text(encoding='utf-8')
    build = cmake.read_text(encoding='utf-8')
    if 'tl_gl_draw' in code or 'gladio_scene.c' in build:
        raise ValueError('Probe already installed')
    start = code.index('void gd_handle_glDrawArrays(')
    i = code.index('    int pe =', start, code.index('\n}', start))
    hook = """    extern void tl_gl_draw(int, int, const unsigned char *, int);
    ArrayBuffer *b = &context->inputBuffer;
    if (b->buffer && b->position >= 0 && b->position <= b->size && b->size <= b->capacity)
        tl_gl_draw(mode, count, (const unsigned char *)b->buffer + b->position, b->size-b->position);
"""
    folder = f'/data/data/{app_id}/files/rootfs/home/xuser-1/.wine/drive_c'
    build += f'\ntarget_sources(gladiorenderer PRIVATE "{lab.as_posix()}/gladio_scene.c")\n'
    build += f'target_compile_definitions(gladiorenderer PRIVATE TL_DIRECTORY=\\"{folder}\\")\n'
    path.write_text(code[:i]+hook+code[i:], encoding='utf-8')
    cmake.write_text(build, encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('copy', type=Path)
    parser.add_argument('test_application_id')
    args = parser.parse_args()
    install(args.copy, args.test_application_id)
