"""Verify the NAVD88 migration is a lossless reparametrization: for arbitrary native-datum
harney/monroe values, OLD_predict(native_h, native_m) should exactly equal
NEW_predict(native_h - HARNEY_OFFSET, native_m - MONROE_OFFSET)."""
import predict_jesup_crest as p

OLD_BETA0, OLD_BH, OLD_BM, OLD_BI = (
    -0.9848785615008423, 0.24632744874944187, 0.641794036004464, 0.009228700176811976)

def old_predict(h, m):
    return OLD_BETA0 + OLD_BH * h + OLD_BM * m + OLD_BI * h * m

test_cases = [(12.82, 7.70), (13.5, 8.0), (10.0, 5.0), (15.0, 9.5), (8.74 + 1.3, 6.63 + 0.95)]
print(f'{"native_h":>9} {"native_m":>9} {"old_predict":>12} {"new_predict(shifted)":>22} {"diff":>10}')
max_diff = 0.0
for h_native, m_native in test_cases:
    old_result = old_predict(h_native, m_native)
    new_result = p.predict(h_native - p.HARNEY_NAVD88_OFFSET, m_native - p.MONROE_NAVD88_OFFSET)
    diff = abs(old_result - new_result)
    max_diff = max(max_diff, diff)
    print(f'{h_native:>9.3f} {m_native:>9.3f} {old_result:>12.6f} {new_result:>22.6f} {diff:>10.2e}')

print(f'\nmax diff: {max_diff:.2e} ft (should be ~0, floating-point noise only)')
print(f'HARNEY_NAVD88_OFFSET={p.HARNEY_NAVD88_OFFSET}, MONROE_NAVD88_OFFSET={p.MONROE_NAVD88_OFFSET}')
