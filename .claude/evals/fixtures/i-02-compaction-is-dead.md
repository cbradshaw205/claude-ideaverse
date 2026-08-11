# Compaction Is Dead: Why Million-Token Windows Ended Context Management

*Clipped from a personal engineering blog, dated 2026-07, named author (independent consultant).*

For two years we built elaborate machinery to work around small context windows —
summarize-and-restart loops, note files on disk, sub-agent architectures whose whole
purpose was giving exploration a clean window. That era is over.

With frontier models now shipping multi-million-token windows, the arithmetic has
flipped. The engineering cost of a compaction pipeline — the tuning, the
lost-detail bugs you only find weeks later, the summarize step's own token bill —
now exceeds the cost of simply keeping everything in context. In our last three
client builds we deleted the compaction layer entirely and observed no quality
regression on tasks up to eight hours of continuous agent work.

The "attention budget" argument was always a claim about models that no longer
exist. Modern attention implementations handle long-range retrieval fine, and the
degradation curves published in 2025 don't reproduce on current models.

Recommendation: stop building context management. Spend the effort on tool quality
instead. If your agent framework still centers compaction, it is solving last
year's problem.
