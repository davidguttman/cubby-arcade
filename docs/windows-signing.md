# Windows code signing

Smart App Control (on by default on many new Windows 11 PCs) refuses to run
unsigned EXEs and DLLs and offers no "Run anyway". The Windows job therefore
signs every `.exe`, `.dll` and `.node` in `dist/CubbyArcade-win32-x64` with
Azure Artifact Signing before the ZIP is made, then verifies each Authenticode
signature. Smoke tests and the published ZIP use the signed files.

Signing switches on when the repository variable `ARTIFACT_SIGNING_PROFILE` is
set. Until then the job builds unsigned and prints a warning. Once on, any
binary that fails verification fails the build, so an unsigned release cannot
publish.

## Pieces

- Azure resource group `cubby-signing` (West US 2), Artifact Signing account
  `cubbyarcade` (Basic SKU), certificate profile `superstruct` or `cubby-arcade` (Public Trust).
- Identity: organization validation for Superstruct International, Inc. (approved
  2026-11-30), profile `superstruct`; it matches the EXE's CompanyName. The Basic
  SKU allows one Public Trust profile, so the earlier individual profile
  `cubby-arcade` was deleted (deletion does not revoke files it already signed).
- GitHub → Azure: app registration `cubby-arcade-github-signing` with one
  federated credential for `repo:davidguttman/cubby-arcade:environment:windows-signing`.
  No client secret exists. The Windows job runs in the `windows-signing`
  environment and holds `id-token: write`.
- Repository variables (IDs, not secrets): `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`,
  `AZURE_SUBSCRIPTION_ID`, `ARTIFACT_SIGNING_ENDPOINT`,
  `ARTIFACT_SIGNING_ACCOUNT`, `ARTIFACT_SIGNING_PROFILE`.

## Setup order

1. Azure account: personal Microsoft account in the US, Pay-As-You-Go
   subscription, billing account type Individual whose legal name and sold-to
   address match the government ID.
2. `az login`, then `desktop/signing/azure-setup.sh accounts`.
3. Portal only: Artifact Signing account → Identity validations → New →
   Individual, Public. Verification of the government ID happens in the
   Microsoft Authenticator / Verified ID flow. Takes 1–20 business days.
4. When the validation is Completed:
   company (preferred) `PROFILE=superstruct VALIDATION_ID=fe524127-5a28-45f2-a08b-f1d9ae851638 desktop/signing/azure-setup.sh profile`
   (Superstruct International, Inc.; set the EXE CompanyName to match), or individual
   `PROFILE=cubby-arcade VALIDATION_ID=57bbd4b5-859c-40e8-bedb-26d5422e061f desktop/signing/azure-setup.sh profile`.
   Both validations were submitted 2026-11-28; whichever completes first can sign,
   and the company profile replaces the individual one when it lands.
5. Run the workflow; the "Verify Authenticode signatures" step prints the
   signer and timestamp.

Identity validation expires; Azure emails 60 days ahead and renewal is on the
same portal page. If it lapses, signing fails and Windows builds fail.
