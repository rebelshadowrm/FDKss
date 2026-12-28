"""Check bounded x86-64 emulation before an original-code test reads its results."""


def bounded_run(uc, start, stop, count=400, *, timeout=1_000_000):
    """Run once. Unicorn may return normally on timeout or instruction exhaustion."""
    # The public suite imports these tests without the optional emulator.
    from unicorn import UC_QUERY_TIMEOUT
    from unicorn.x86_const import UC_X86_REG_RIP

    uc.emu_start(start, stop, timeout=timeout, count=count)
    expired = uc.query(UC_QUERY_TIMEOUT)
    rip = uc.reg_read(UC_X86_REG_RIP)
    if expired or rip != stop:
        reason = 'emulator timeout' if expired else 'unexpected stop without timeout'
        raise AssertionError(
            f'{reason} at {rip:#x}, expected {stop:#x} from {start:#x} '
            f'(timeout={timeout} us, count={count}, UC_QUERY_TIMEOUT={expired})'
        )
