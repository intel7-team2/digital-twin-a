"""2A line bridge: the only Python program that writes to the PLC.

Design: docs/bridge-plan.md. One PLC connection, one scan loop, one write queue.
Everything else (Factory I/O, HMI, live API, collector) reads the snapshot and asks the queue to write.
"""

__version__ = "0.1.0"
