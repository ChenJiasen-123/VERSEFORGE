# Expand-v1 saved-anchor v4/v5 paired supplement

- Source run: `live-haizi-expand-v1-v5score-01`; state completed.
- Samples: 16 (8 topics × 2 repetitions); expansion and v4 regeneration calls: 0.
- V4: qualified 13/16 (0.8125); qualified-poem style 61.4024.
- V5: qualified 13/16 (0.8125); qualified-poem style 65.8121.
- Format-pass rate: V4 0.8750 (14/16); V5 0.8125 (13/16); V5 format repairs: 5.
- Primary winner (qualification rate, then qualified-poem style): **v5**.
- Topic-equal paired results among topics with jointly eligible repetitions: 7 wins / 0 ties / 1 losses (8 topics).
- Successful API calls: 40 (deepseek-flash 21 = 16 initial generations + 5 form repairs; deepseek-chat 19 = 16 judges + 3 JSON retries); tokens: 106111 input + 28250 output = 134361 total; cache hits: 0.
- No anchor expansion, v4 regeneration, or AB/BA judge calls were made.
- Cost in ledger is zero because configured prices are null; this is not a provider invoice amount.
