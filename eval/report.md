# Báo cáo eval Rõ Luật

- Run: 2026-12-24T15:11:13.624703+00:00
- Release: v0.1.0-dev
- Live: False

## Chỉ số

| Chỉ số | Giá trị |
|---|---|
| tier1_accuracy | 1.0 |
| tier2_accuracy | 0.0 |
| refusal_accuracy | 1.0 |
| trap_time_accuracy | 1.0 |
| cited_rate | 1.0 |
| total_cases | 12 |
| passed_cases | 11 |

## Từng ca

| id | type | passed | behavior |
|---|---|---|---|
| a001 | assess | True | answer |
| a002 | assess | True | answer |
| a003 | assess | True | answer |
| a004 | assess | True | answer |
| a005 | assess | True | answer |
| a006 | assess | True | answer |
| a007 | assess | True | answer |
| a008 | assess | True | refuse |
| q001 | ask | False | refuse |
| q002 | out_of_scope | True | refuse |
| q003 | out_of_scope | True | refuse |
| t001 | trap_time | True | answer |
