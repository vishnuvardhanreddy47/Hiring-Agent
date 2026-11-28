"""Use Semantic Kernel's @kernel_function when installed; otherwise a harmless no-op decorator."""
try:  # pragma: no cover
    from semantic_kernel.functions import kernel_function
    SK_AVAILABLE = True
except Exception:  # pragma: no cover
    SK_AVAILABLE = False

    def kernel_function(*_a, **_k):
        def deco(fn):
            return fn
        return deco
