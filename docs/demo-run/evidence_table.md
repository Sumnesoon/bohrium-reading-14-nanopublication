# Assertion / evidence table

Each assertion lists subject, relation, object, the minimal evidence span, and its page/character offsets into the extracted page text.

| # | Assertion | Relation | Page | Support |
|---|---|---|---|---|
| 1 | RefreshKV with QC=5 recovers 52% of full-attention performance on the HTML to TSV task for Llama-3.1-8B. | RefreshKV (QC=5): recovers -> full-attention performance | 6 | supported |
| | > On HTML to TSV task, RefreshKV with QC = 5 recovers 52% and 42% of performance for Llama-3.1-8B and Qwen2- 7B respectively. | | p6 [2355,2478) | direct |
| | > 3.1-8B, comparing QC = 5 and S = 10 , employing dynamic stride consistently achieves better performance with similar or less decoding time for all three tasks. | | p6 [4191,4350) | indirect |
| 2 | Eviction-based methods H2O and SnapKV achieve a 0 F1 score on the HTML to TSV task. | H2O and SnapKV: fails_on -> HTML to TSV task | 2,6 | supported |
| | > While eviction-based methods such as H2O and SnapKV fail completely in HTML to TSV task (Ye et al., 2025), achieving 0 F1 score, RefreshKV recovers 52% of the performance. | | p2 [2724,2895) | direct |
| | > While SnapKV performs better than the other two baselines on RULER, it shows severe performance degradation on the HTML to TSV task, achieving 0 F-1 scores for the former. | | p6 [1983,2154) | indirect |
| | > While both methods begin with a similar perplexity ratio compared to vanilla (step 0-16), SnapKV’s performance degrades as generation proceeds, whereas RefreshKV maintains a stable ratio, highlighting the benefit of refreshing the small KV cache during generation. | | p6 [1235,1499) | insufficient |
| 3 | RefreshKV outperforms eviction-based methods with a similar level of speed-up. | RefreshKV: outperforms -> eviction-based methods | 2,5,9 | supported |
| | > Our experiments show that RefreshKV outperforms eviction-based methods in both these settings, with similar level of speed-up. | | p2 [2172,2298) | direct |
| | > Finally, we show that continued pre-training the model with RefreshKV can further improve the performance-efficiency trade-off. | | p9 [102,229) | insufficient |
| | > For both models, RefreshKV achieves better perplexity and comparable inference speeds compared to StreamingLLM and SnapKV for QC = 10 . | | p5 [3193,3328) | insufficient |
| 4 | The performance gain of RefreshKV comes from refreshing the partial KV cache rather than from occasional full-attention steps. | refreshing the partial KV cache: causes -> performance gain of RefreshKV | 2,7 | supported |
| | > This shows that the gain of RefreshKV mostly comes from refreshing the partial KV cache, instead of performing occasion full attention over the entire cache. | | p7 [2505,2662) | direct |
| | > To tease apart the performance gains from occasional full attention step and updating the small KV , we present two ablation setting for RefreshKV: (1) w/o refresh which performs attention over the full KV cache at the fixed stride of S but without refreshing the partial cache. | | p7 [1580,1858) | indirect |
| | > Full KV t=1 SnapKV RefreshKV   (Ours) 2) Refresh partial cache based  on attention scores Tokens generated at previous decoding steps Token generated at step t Chain-of-key task Input Your task is to generate a chain of 10  keys from the context, such that the  ﬁrst word of the current key is the  second word of the previous key. | | p2 [0,331) | indirect |
| 5 | Dynamic stride consistently achieves better performance with similar or less decoding time than a fixed stride. | dynamic stride: outperforms -> fixed stride | 6,7 | supported |
| | > 3.1-8B, comparing QC = 5 and S = 10 , employing dynamic stride consistently achieves better performance with similar or less decoding time for all three tasks. | | p6 [4191,4350) | direct |
| | > For Qwen2-7B, dynamic stride achieves better performance across all three 6 | | p6 [4405,4480) | indirect |
| | > To tease apart the performance gains from occasional full attention step and updating the small KV , we present two ablation setting for RefreshKV: (1) w/o refresh which performs attention over the full KV cache at the fixed stride of S but without refreshing the partial cache. | | p7 [1580,1858) | indirect |
| 6 | For Llama-3.1-8B, a query-comparison threshold of 0.85 achieves similar performance to thresholds 0.90 and 0.95. | threshold 0.85: equivalent_to -> thresholds 0.90 and 0.95 | 5,12 | supported |
| | > We can see that for Llama-3.1-8B, setting a threshold of 0.85 achieves similar performance for both stride compared to 0.90 and 0.95. | | p12 [2902,3035) | direct |
| | > For RefreshKV , we report results for two different query comparison strides {5, 10} with a similarity threshold s of 0.85 for Llama-3.1-8B and 0.95 for Qwen2-7B. | | p5 [1834,1996) | indirect |
| 7 | RefreshKV keeps the full KV cache, so it gains no memory-footprint reduction but achieves inference speedups. | RefreshKV: enables -> inference speedups |  | unsupported |
