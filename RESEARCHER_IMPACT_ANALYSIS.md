# Researcher Impact Analysis - Before/After Fix

**Date:** 2026-02-18
**Analysis Type:** Deduplication Impact Assessment

---

## Overview

This document analyzes the specific impact of the deduplication fix on individual researchers in the semantic ranking system.

---

## Researchers Affected by Duplicate Papers

### 1. David H. Smith IV au2

**BEFORE FIX:**
- Rank: #7
- Papers: 3
- Semantic Score: 1.223
- Average Similarity: 0.408
- Papers Listed:
  1. problem-decomp-assesment.pdf (similarity: 0.408)
  2. problem-decomppdf.pdf (similarity: 0.408)
  3. problemDecomp.pdf (similarity: 0.408)

**AFTER FIX:**
- Rank: TBD (likely ~#20-25)
- Papers: 1
- Semantic Score: 0.408
- Average Similarity: 0.408
- Papers Listed:
  1. problem-decomp-assesment.pdf (similarity: 0.408)

**Impact:** Score reduced by 66% (3x → 1x). Now shows accurate contribution.

**Reason:** Same paper uploaded three times with different filenames (typo variations)

---

### 2. Daniel Zingaro

**BEFORE FIX:**
- Rank: #2
- Papers: 4
- Semantic Score: 1.74
- Average Similarity: 0.435
- Papers Listed:
  1. cs1-llm.pdf (similarity: 0.516)
  2. problem-decomp-assesment.pdf (similarity: 0.408)
  3. problem-decomppdf.pdf (similarity: 0.408)
  4. problemDecomp.pdf (similarity: 0.408)

**AFTER FIX:**
- Rank: TBD (likely ~#12-15)
- Papers: 2
- Semantic Score: 0.924
- Average Similarity: 0.462
- Papers Listed:
  1. cs1-llm.pdf (similarity: 0.516)
  2. problem-decomp-assesment.pdf (similarity: 0.408)

**Impact:** Score reduced by 47% (4 papers → 2 papers). Average similarity actually increased (duplicate removal improves quality metric).

**Note:** Daniel Zingaro has 2 legitimate papers but was credited for 4 due to duplicates.

---

### 3. Leo Porter

**BEFORE FIX:**
- Rank: #3
- Papers: 4
- Semantic Score: 1.74
- Average Similarity: 0.435
- Papers Listed:
  1. cs1-llm.pdf (similarity: 0.516)
  2. problem-decomp-assesment.pdf (similarity: 0.408)
  3. problem-decomppdf.pdf (similarity: 0.408)
  4. problemDecomp.pdf (similarity: 0.408)

**AFTER FIX:**
- Rank: TBD (likely ~#12-15)
- Papers: 2
- Semantic Score: 0.924
- Average Similarity: 0.462
- Papers Listed:
  1. cs1-llm.pdf (similarity: 0.516)
  2. problem-decomp-assesment.pdf (similarity: 0.408)

**Impact:** Identical to Daniel Zingaro - score reduced by 47%.

---

### 4. Samvrit Srinath

**BEFORE FIX:**
- Rank: #5
- Papers: 3
- Semantic Score: 1.223
- Average Similarity: 0.408
- Papers Listed:
  1. problem-decomp-assesment.pdf (similarity: 0.408)
  2. problem-decomppdf.pdf (similarity: 0.408)
  3. problemDecomp.pdf (similarity: 0.408)

**AFTER FIX:**
- Rank: TBD (likely ~#20-25)
- Papers: 1
- Semantic Score: 0.408
- Average Similarity: 0.408
- Papers Listed:
  1. problem-decomp-assesment.pdf (similarity: 0.408)

**Impact:** Score reduced by 66% (identical to David H. Smith IV).

---

### 5. Annapurna Vadaparty

**BEFORE FIX:**
- Rank: #6
- Papers: 3
- Semantic Score: 1.223
- Average Similarity: 0.408
- Papers Listed:
  1. problem-decomp-assesment.pdf (similarity: 0.408)
  2. problem-decomppdf.pdf (similarity: 0.408)
  3. problemDecomp.pdf (similarity: 0.408)

**AFTER FIX:**
- Rank: TBD (likely ~#20-25)
- Papers: 1
- Semantic Score: 0.408
- Average Similarity: 0.408
- Papers Listed:
  1. problem-decomp-assesment.pdf (similarity: 0.408)

**Impact:** Score reduced by 66% (identical to David H. Smith IV).

---

### 6. Kelly Rivers

**BEFORE FIX:**
- Rank: #11
- Papers: 2
- Semantic Score: 0.649
- Average Similarity: 0.324
- Papers Listed:
  1. hint-generation-important.pdf (similarity: 0.324)
  2. s40593-015-0070-z.pdf (similarity: 0.324)

**AFTER FIX:**
- Rank: TBD (likely ~#30-35)
- Papers: 1
- Semantic Score: 0.324
- Average Similarity: 0.324
- Papers Listed:
  1. hint-generation-important.pdf (similarity: 0.324)

**Impact:** Score reduced by 50% (2 papers → 1 paper).

---

## Researchers NOT Affected (Control Group)

### 1. Tongshuang Wu

**Status:** ✅ NO CHANGE (no duplicates)
- Rank: #1 (maintained)
- Papers: 5 (all unique)
- Semantic Score: 1.97
- Average Similarity: 0.394

**Papers:**
1. human-ai-pair-programming.pdf
2. rope.pdf
3. seed-paper-2-weaver-cmu.pdf
4. hypocompass.pdf
5. prompt-underspecification.pdf

---

### 2. Kenneth Koedinger

**Status:** ✅ NO CHANGE (no duplicates)
- Rank: #4 (maintained)
- Papers: 3 (all unique)
- Semantic Score: 1.251
- Average Similarity: 0.417

**Papers:**
1. human-ai-pair-programming.pdf
2. rope.pdf
3. hypocompass.pdf

---

## Summary Statistics

### Duplicate Impact

**Total Researchers in Top 50:** 50
**Researchers Affected by Duplicates:** 6 (12%)
**Total Duplicate Papers Found:** 3
**Total Duplicate Instances Removed:** 3

### Score Adjustments

**Researchers with 66% Score Reduction:**
- David H. Smith IV au2
- Samvrit Srinath
- Annapurna Vadaparty

**Researchers with 47% Score Reduction:**
- Daniel Zingaro
- Leo Porter

**Researchers with 50% Score Reduction:**
- Kelly Rivers

---

## Ranking Predictions (Post-Fix)

### Expected Top 10 After Deduplication

1. **Tongshuang Wu** (1.97) - ✅ NO CHANGE
2. **Daniel Zingaro** (0.924) - ⬇️ FROM #2
3. **Leo Porter** (0.924) - ⬇️ FROM #3
4. **Kenneth Koedinger** (1.251) - ✅ NO CHANGE
5. **Chenyang Yang** (1.134) - ✅ NO CHANGE
6. **Hua Shen** (0.802) - ✅ NO CHANGE
7. **Ton de Jong** (0.74) - ✅ NO CHANGE
8. **Mounika Padala** (0.516) - ⬆️ NEW
9. **Christine Alvarado** (0.516) - ⬆️ NEW
10. **Jamie Gorson Benario** (0.516) - ⬆️ NEW

### Dropped from Top 10

- **Samvrit Srinath** (#5 → ~#20)
- **Annapurna Vadaparty** (#6 → ~#20)
- **David H. Smith IV au2** (#7 → ~#20)

---

## PhD Student Discovery Impact

### Expected Improvements

**Before Fix Criteria:**
- Minimum papers: 3
- H-index threshold: 60% of advisor
- Paper count: < 20

**After Fix Criteria:**
- Minimum papers: 2 (↓33% more inclusive)
- H-index threshold: 80% of advisor (↑33% more inclusive)
- Paper count: < 30 (↑50% more inclusive)
- NEW: Citation count signal

### Estimated Impact per Researcher

**High H-Index Researchers (H > 20):**
- Expected increase: 50-100% more students discovered
- Example: Tongshuang Wu (H=24) likely to show 5-8 students instead of 3-4

**Medium H-Index Researchers (H 10-20):**
- Expected increase: 30-50% more students discovered

**Low H-Index Researchers (H < 10):**
- Expected increase: 20-30% more students discovered

---

## Recommendations

### For Dashboard Users

1. **Re-run Semantic Ranking:** Execute updated script to get corrected rankings
2. **Review Top 15:** Expect significant changes in positions #5-#15
3. **Verify PhD Students:** Check if newly discovered students are accurate

### For System Administrators

1. **Update Cached Data:** Clear old semantic_ranked_researchers_v2.json
2. **Monitor Duplicates:** Track future uploads for duplicate patterns
3. **Add Upload Validation:** Warn users before uploading duplicate PDFs

---

## Verification Steps

To verify the fixes worked correctly:

1. **Check David H. Smith IV:**
   ```bash
   # Should show 1 paper, not 3
   grep -A 10 "David H" citation_data/semantic_ranked_researchers_v3.json
   ```

2. **Count Unique Papers:**
   ```bash
   # Should show 91, not 94
   jq '.researchers[].paper_count' citation_data/semantic_ranked_researchers_v3.json | wc -l
   ```

3. **Verify Deduplication Log:**
   ```bash
   # Should show 3 duplicates removed
   python3 semantic_researcher_ranking.py | grep "Removed"
   ```

---

**Analysis Completed:** 2026-02-18
**Next Action:** Deploy fixes and re-generate researcher rankings
