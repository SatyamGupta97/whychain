"""Question bank: each question is a ladder of "why" probes.

Level 0 is the opening question. Every later level digs one step deeper into
the same idea. key_points are what a correct answer must contain; they are what
the grader checks against, so the grading rests on hand-written facts instead
of whatever the model happens to believe.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Level:
    prompt: str
    key_points: tuple[str, ...]


@dataclass(frozen=True)
class Question:
    id: str
    subject: str  # "OS", "DBMS" or "CN"
    topic: str
    levels: tuple[Level, ...]


QUESTIONS: tuple[Question, ...] = (
    Question(
        id="os-deadlock",
        subject="OS",
        topic="Deadlocks",
        levels=(
            Level(
                "What is a deadlock?",
                (
                    "two or more processes are each waiting for a resource another one holds",
                    "the waiting forms a cycle, so none of them can ever proceed",
                ),
            ),
            Level(
                "What conditions have to hold at the same time for a deadlock to happen?",
                ("mutual exclusion", "hold and wait", "no preemption", "circular wait"),
            ),
            Level(
                "Why does making every process acquire locks in one fixed global order prevent deadlock?",
                (
                    "it breaks the circular wait condition",
                    "a cycle would need some process to wait for a lower-ordered lock while holding a higher one, which the order forbids",
                ),
            ),
            Level(
                "Why don't real operating systems use the Banker's algorithm to avoid deadlock?",
                (
                    "it needs each process's maximum resource needs in advance, which is rarely known",
                    "running the safety check on every request is expensive",
                    "processes and resources change dynamically",
                ),
            ),
        ),
    ),
    Question(
        id="os-virtual-memory",
        subject="OS",
        topic="Virtual memory",
        levels=(
            Level(
                "What is virtual memory?",
                (
                    "each process gets its own address space",
                    "virtual addresses are mapped to physical memory through page tables",
                    "lets programs use more memory than physically exists by paging to disk",
                ),
            ),
            Level(
                "If we already have page tables, why do we need a TLB?",
                (
                    "page tables live in memory, so every access would need extra memory reads to translate",
                    "the TLB caches recent translations so most accesses skip the page-table walk",
                ),
            ),
            Level(
                "Why does a context switch between processes hurt TLB performance, and how do CPUs reduce that?",
                (
                    "the TLB entries belong to the old address space, so they are flushed or invalid",
                    "the new process starts with misses",
                    "tagging entries with an address-space ID (ASID or PCID) avoids the full flush",
                ),
            ),
        ),
    ),
    Question(
        id="os-threads",
        subject="OS",
        topic="Processes and threads",
        levels=(
            Level(
                "What is the difference between a process and a thread?",
                (
                    "threads of one process share its address space, heap and open files",
                    "each thread has its own stack and registers",
                    "processes are isolated from each other",
                ),
            ),
            Level(
                "Why is switching between threads cheaper than switching between processes?",
                (
                    "threads share the address space, so there is no page table switch",
                    "no TLB flush is needed",
                    "less state has to be saved and restored",
                ),
            ),
            Level(
                "Why can two threads incrementing the same counter lose updates?",
                (
                    "count++ is a read, modify, write sequence, not one atomic step",
                    "the threads can interleave so both read the same old value",
                    "fix it with a lock or an atomic increment",
                ),
            ),
            Level(
                "Why doesn't marking that counter volatile fix the lost updates?",
                (
                    "volatile only guarantees visibility of the latest value",
                    "it does not make the read, modify, write sequence atomic",
                ),
            ),
        ),
    ),
    Question(
        id="dbms-index",
        subject="DBMS",
        topic="Indexing",
        levels=(
            Level(
                "What does a database index do?",
                (
                    "a separate data structure, usually a B+ tree, that finds rows without scanning the whole table",
                    "it speeds up reads but costs extra writes and storage",
                ),
            ),
            Level(
                "Why do databases use B+ trees instead of binary search trees?",
                (
                    "high fan-out makes the tree very shallow",
                    "each node fits a disk page, so a lookup needs only a few page reads",
                    "leaves are linked, which makes range scans fast",
                ),
            ),
            Level(
                "Why might the database ignore your index and do a full table scan anyway?",
                (
                    "when the query matches a large fraction of rows, index lookups mean many random reads that cost more than one sequential scan",
                    "or the index cannot be used, for example a function on the column or a leading wildcard",
                ),
            ),
            Level(
                "Why doesn't a composite index on (a, b) help a query that filters only on b?",
                (
                    "the index is sorted by a first, then by b within each a",
                    "so b values are scattered across the index",
                    "the leftmost prefix rule: only queries using a can seek into it",
                ),
            ),
        ),
    ),
    Question(
        id="dbms-acid",
        subject="DBMS",
        topic="Transactions",
        levels=(
            Level(
                "What does ACID stand for in databases?",
                ("atomicity", "consistency", "isolation", "durability"),
            ),
            Level(
                "How does a database keep a committed transaction if it crashes right after the commit?",
                (
                    "it writes the changes to a write-ahead log first",
                    "the log is flushed to disk before the commit is acknowledged",
                    "on restart it replays the log to recover",
                ),
            ),
            Level(
                "Why write to a log first instead of writing the data pages directly at commit?",
                (
                    "appending to the log is sequential and fast, page writes are random and slow",
                    "data pages can be flushed to disk lazily later",
                    "many commits can share one log flush (group commit)",
                ),
            ),
            Level(
                "Why does the READ COMMITTED isolation level still allow a non-repeatable read?",
                (
                    "each statement sees the latest committed data at the time it runs",
                    "another transaction can commit a change between your two reads",
                    "so the same query in one transaction can return different values",
                ),
            ),
        ),
    ),
    Question(
        id="dbms-normalization",
        subject="DBMS",
        topic="Normalization",
        levels=(
            Level(
                "What is normalization, and why do we normalize tables?",
                (
                    "organizing tables so each fact is stored once",
                    "removes redundancy",
                    "avoids insert, update and delete anomalies",
                ),
            ),
            Level(
                "Why does storing the same fact in many rows cause an update anomaly?",
                (
                    "the fact has to be updated in every copy",
                    "if one copy is missed the data becomes inconsistent",
                ),
            ),
            Level(
                "Why would a team deliberately denormalize a schema?",
                (
                    "joins are expensive at scale",
                    "read-heavy workloads and reporting get faster with fewer joins",
                    "they accept extra write work and the risk of inconsistency",
                ),
            ),
        ),
    ),
    Question(
        id="cn-tcp-udp",
        subject="CN",
        topic="TCP and UDP",
        levels=(
            Level(
                "What is the difference between TCP and UDP?",
                (
                    "TCP is connection-oriented, reliable and keeps order",
                    "TCP has flow and congestion control",
                    "UDP is connectionless with no delivery or order guarantees and less overhead",
                ),
            ),
            Level(
                "Why does TCP need a three-way handshake instead of just two messages?",
                (
                    "both sides must send and confirm each other's initial sequence numbers",
                    "it protects against old duplicate connection requests being accepted",
                ),
            ),
            Level(
                "Why do video calls and online games often prefer UDP?",
                (
                    "late data is useless for real-time media",
                    "TCP retransmissions and head-of-line blocking add delay",
                    "the application can tolerate or handle some loss itself",
                ),
            ),
            Level(
                "Why was QUIC built on top of UDP instead of as a new transport protocol?",
                (
                    "middleboxes and firewalls block unknown IP protocols, so new transports cannot be deployed",
                    "UDP already passes through almost everything",
                    "it can live in user space and evolve without OS kernel changes",
                ),
            ),
        ),
    ),
    Question(
        id="cn-dns",
        subject="CN",
        topic="DNS",
        levels=(
            Level(
                "What does DNS do, and how does a lookup work?",
                (
                    "it maps domain names to IP addresses",
                    "a resolver asks the root, then the TLD server, then the authoritative server",
                    "answers are cached",
                ),
            ),
            Level(
                "Why does DNS mostly use UDP instead of TCP?",
                (
                    "queries and answers are small and fit in one packet",
                    "no handshake means a faster lookup",
                    "it falls back to TCP for large responses",
                ),
            ),
            Level(
                "Why can a DNS change take hours to reach everyone?",
                (
                    "records are cached by resolvers, operating systems and browsers",
                    "each cached record lives until its TTL expires",
                    "so old answers keep being served until then",
                ),
            ),
        ),
    ),
)

SUBJECTS = ("OS", "DBMS", "CN")


def by_id(question_id: str) -> Question:
    for question in QUESTIONS:
        if question.id == question_id:
            return question
    raise KeyError(question_id)
