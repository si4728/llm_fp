"""Optional top-level stage timing; existing experiment behavior is unchanged."""
from contextlib import nullcontext


def stage(backend, name):
    timer = getattr(backend, 'stage', None)
    return timer(name) if timer else nullcontext()


def record_binding(backend, tool, arguments):
    recorder=getattr(backend,'record_binding',None)
    if recorder:recorder(tool,arguments)
