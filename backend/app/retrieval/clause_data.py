from dataclasses import dataclass


@dataclass(frozen=True)
class ClauseData:
    number: str
    heading: str
    page: int
    is_exclusion: bool
    text: str


CLAUSES = [
    ClauseData("1.1", "Own damage cover", 1, False,
        "Loss or damage to the insured vehicle caused by accident, fire, explosion, theft, riot, flood, earthquake or landslide is covered."),
    ClauseData("1.2", "Total loss and settlement limit", 1, False,
        "If the cost of repair exceeds 75% of the IDV, the claim is settled as a total loss at the IDV less salvage value. The amount payable never exceeds the IDV."),
    ClauseData("1.3", "Theft of the vehicle", 1, False,
        "If the insured vehicle is stolen and not recovered, the claim is settled at the IDV less the deductibles. A police report is required."),
    ClauseData("2.1", "Exclusion: intoxicated or unlicensed driver", 2, True,
        "No cover for damage while the driver is under the influence of alcohol or drugs, or does not hold a valid driving licence."),
    ClauseData("2.2", "Exclusion: wear and tear", 2, True,
        "No cover for normal wear and tear, mechanical or electrical breakdown, or consequential loss."),
    ClauseData("2.3", "Exclusion: geographical area", 2, True,
        "Cover applies only within India. Damage that occurs outside India is not covered."),
    ClauseData("3.1", "Deductibles", 3, False,
        "The compulsory and voluntary deductibles are subtracted from every own-damage claim."),
    ClauseData("3.2", "Zero depreciation add-on", 3, False,
        "If the zero depreciation add-on is active, no depreciation is applied to replaced parts, up to two claims per policy year."),
    ClauseData("3.3", "Depreciation on replaced parts", 3, False,
        "Without the zero depreciation add-on, replaced parts are depreciated: metal parts by vehicle age from 5% to 50%, fibre and plastic parts 30%, rubber, battery and tyre parts 50%, glass 0%. Labour is not depreciated."),
    ClauseData("4.1", "Reporting a claim", 4, False,
        "The insured must report the incident within 7 days, or the insurer may reject the claim."),
    ClauseData("4.2", "Documents required", 4, False,
        "The claim form, registration certificate, driving licence, repair estimate and photographs of the damage must be provided."),
    ClauseData("4.3", "Police report requirement", 4, False,
        "A police report is required for theft, fire, third-party injury, and any claim where the damage exceeds 50,000 rupees."),
]