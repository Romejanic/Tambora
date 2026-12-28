#!/usr/bin/env python3
"""Compiled materials (src/render/matgen.cpp): the body of every opcode of the interpreter, cut out of the PREPROCESSED source of a shader
that includes shaders/lib/vm.glsl with VM_COMPILED. The interpreter stays the one definition; the material compiler pastes these bodies with
constant ip, op, d, mode, next and w0, each inside `do { } while (false)` so that its `break` ends it as it ended the case.

cut(text, ops) -> (start, {opcode number: body}): start is what vmRun does before its loop; ops maps OP_ names to numbers (shaders/shared/vm_ops.h)."""
import re


def ops_of(header_text):
    return {m.group(1): int(m.group(2)) for m in re.finditer(r'const uint (OP_\w+)\s*=\s*(\d+)u;', header_text)}


def _match(text, i):
    """index after the brace that closes the one at text[i] == '{'"""
    depth = 0
    for k in range(i, len(text)):
        c = text[k]
        if c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                return k + 1
    raise ValueError('unbalanced braces')


def _cases(body, ops):
    """{opcode number: statements} of the top-level labels of a switch body; a group that does not end in break or return gets the next"""
    labels, depth, k = [], 0, 0
    lab = re.compile(r'case\s+(OP_\w+)\s*:|default\s*:')
    while k < len(body):
        c = body[k]
        if c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
        elif depth == 0:
            m = lab.match(body, k)
            if m and (k == 0 or not (body[k - 1].isalnum() or body[k - 1] == '_')):
                labels.append((k, m.end(), m.group(1)))
                k = m.end()
                continue
        k += 1
    groups = []  # [names], text
    for n, (a, b, name) in enumerate(labels):
        end = labels[n + 1][0] if n + 1 < len(labels) else len(body)
        stmt = body[b:end]
        if groups and not groups[-1][1].strip():
            groups[-1][0].append(name)
            groups[-1][1] = stmt
        else:
            groups.append([[name], stmt])
    cases = {}
    for n, (names, stmt) in enumerate(groups):
        full, m = stmt, n
        while not re.search(r'(break|return[^;]*);\s*$', full.strip()) and m + 1 < len(groups):
            m += 1
            full += groups[m][1]
        for name in names:
            if name and name in ops:
                cases[ops[name]] = full
    return cases


def _switch(text, at):
    """(start of `[[branch]] switch (op) {` or `switch (op) {` from at, body, index after its closing brace)"""
    s = text.index('switch (op) {', at)
    i = text.index('{', s)
    j = _match(text, i)
    if text[:s].rstrip().endswith('[[branch]]'):
        s = text[:s].rstrip().rindex('[[branch]]')
    return s, text[i + 1:j - 1], j


_N = r'(?:OP_\w+|op)'
_guard = re.compile(r'\s*'.join(_N if t == 'N' else re.escape(t) for t in '( ( ( ( ( N ) < 32u ? VM_OPS0 : ( N ) < 64u ? VM_OPS1 : ( N ) < 96u ? VM_OPS2 : VM_OPS3 ) >> ( ( N ) & 31u ) ) & 1u ) != 0u )'.split()))


def cut(text, ops):
    """{opcode: statements to paste}. Closures: the shared block with only this closure's case of its switch, in a block of its own. The question whether the scene
    has the opcode at all (VO in lib/vm.glsl) goes: a program that is pasted has it, and matgen.cpp estimates the compile time from the length of the text"""
    text = _guard.sub('true', text).replace(' && true', '')
    at = text.index('void vmRun(')
    start = text[text.index('{', at) + 1:text.index('for (uint guard', at)]
    head = 'if (op >= OP_CL_DIFFUSE && op <= OP_CL_METALLIC) {'
    i = text.index(head, at) + len(head) - 1
    j = _match(text, i)
    closure = text[i + 1:j - 1].replace('ip = next; continue;', 'break;')  # each way out of the block ends this instruction
    assert 'return' not in closure and 'continue' not in closure, 'closure block: unexpected way out'
    s, inner, e = _switch(closure, 0)
    pre, post, cl = closure[:s], closure[e:], _cases(inner, ops)
    f = pre.index('op == OP_CL_DIFFUSE ||'); f0 = pre.rindex('if (', 0, pre.rindex('&&', 0, f)); f1 = _match(pre, pre.index('{', f))
    fast_cut = pre[:f0] + pre[f1:]  # the other closures never take the short forms
    out = {}
    for name, op in ops.items():
        if name.startswith('OP_CL_') and ops['OP_CL_DIFFUSE'] <= op <= ops['OP_CL_METALLIC']:
            g = op == ops['OP_CL_GLOSSY']  # the short forms of diffuse and glossy read their operands where `glossy` says: fixed here
            p = (pre if op in (ops['OP_CL_DIFFUSE'], ops['OP_CL_GLOSSY']) else fast_cut).replace('(glossy ? 2u : 1u)', '2u' if g else '1u').replace('A3(glossy ? 4u : 2u, glossy ? 6u : 4u)', 'A3(4u, 6u)' if g else 'A3(2u, 4u)')
            assert not re.search(r'\b(A1|A3|IM|IF|vmTable|opr)\(glossy|vK = [^;]*glossy', p), 'closure block: an operand read depends on glossy'
            out[op] = p + ' do {' + cl.get(op, 'break;') + '} while (false); ' + post
    s, body, _ = _switch(text, j)
    for op, b in _cases(body, ops).items():
        out.setdefault(op, b)
    assert not any('VM_OPS' in b for b in out.values()), 'VO in lib/vm.glsl has another form'
    return start, out
