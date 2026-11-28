#!/usr/bin/env bash
# Azure Artifact Signing setup for the Windows release (docs/windows-signing.md).
#   accounts  after `az login`: provider, account, verifier role, GitHub OIDC identity, repo variables
#   profile   after identity validation is Completed: certificate profile, signer role, switch signing on
# Every step is idempotent; reruns reuse existing resources.
set -euo pipefail
REPO=davidguttman/cubby-arcade
GROUP=${GROUP:-cubby-signing}
LOCATION=${LOCATION:-westus2}
ENDPOINT=${ENDPOINT:-https://wus2.codesigning.azure.net/}
ACCOUNT=${ACCOUNT:-cubbyarcade}
PROFILE=${PROFILE:-cubby-arcade}
APP_NAME=${APP_NAME:-cubby-arcade-github-signing}
ENVIRONMENT=windows-signing

role_id() { az role definition list --query "[?contains(roleName, '$1')].name | [0]" -o tsv; }
account_id() { az artifact-signing show -g "$GROUP" -n "$ACCOUNT" --query id -o tsv; }

accounts() {
  local sub tenant me app sp
  sub=$(az account show --query id -o tsv); tenant=$(az account show --query tenantId -o tsv)
  me=$(az ad signed-in-user show --query id -o tsv)
  az provider register --namespace Microsoft.CodeSigning --wait
  az group create -n "$GROUP" -l "$LOCATION" -o none
  az artifact-signing show -g "$GROUP" -n "$ACCOUNT" -o none 2>/dev/null ||
    az artifact-signing create -g "$GROUP" -n "$ACCOUNT" -l "$LOCATION" --sku Basic -o none
  az role assignment create --assignee-object-id "$me" --assignee-principal-type User \
    --role "$(role_id 'Identity Verifier')" --scope "$(account_id)" -o none
  app=$(az ad app list --display-name "$APP_NAME" --query '[0].appId' -o tsv)
  [ -n "$app" ] || app=$(az ad app create --display-name "$APP_NAME" --query appId -o tsv)
  sp=$(az ad sp show --id "$app" --query id -o tsv 2>/dev/null || az ad sp create --id "$app" --query id -o tsv)
  # GitHub may present either subject form; the immutable one embeds owner/repo IDs.
  local ids subject name
  ids=$(gh api "repos/$REPO" -q '"repo:\(.owner.login)@\(.owner.id)/\(.name)@\(.id)"')
  for subject in "repo:$REPO:environment:$ENVIRONMENT" "$ids:environment:$ENVIRONMENT"; do
    name=github-$ENVIRONMENT; [[ $subject == *@* ]] && name=$name-immutable
    az ad app federated-credential list --id "$app" --query "[?subject=='$subject'].name" -o tsv | grep -q . ||
      az ad app federated-credential create --id "$app" --parameters "{\"name\":\"$name\",\"issuer\":\"https://token.actions.githubusercontent.com\",\"subject\":\"$subject\",\"audiences\":[\"api://AzureADTokenExchange\"]}" -o none
  done
  # IDs, not secrets. ARTIFACT_SIGNING_PROFILE is set last, in `profile`; it switches signing on.
  gh variable set AZURE_CLIENT_ID -R "$REPO" -b "$app"
  gh variable set AZURE_TENANT_ID -R "$REPO" -b "$tenant"
  gh variable set AZURE_SUBSCRIPTION_ID -R "$REPO" -b "$sub"
  gh variable set ARTIFACT_SIGNING_ENDPOINT -R "$REPO" -b "$ENDPOINT"
  gh variable set ARTIFACT_SIGNING_ACCOUNT -R "$REPO" -b "$ACCOUNT"
  echo "Ready for identity validation: portal → Artifact Signing account $ACCOUNT → Identity validations → New → Individual (Public)."
}

profile() {
  local validation app sp profile_id state
  validation=${VALIDATION_ID:?Set VALIDATION_ID to the Completed identity validation id from the portal}
  # A create attempted before validation completes can leave a failed profile; replace it.
  state=$(az artifact-signing certificate-profile show -g "$GROUP" --account-name "$ACCOUNT" -n "$PROFILE" --query provisioningState -o tsv 2>/dev/null || true)
  if [ -n "$state" ] && [ "$state" != Succeeded ]; then
    az artifact-signing certificate-profile delete -g "$GROUP" --account-name "$ACCOUNT" -n "$PROFILE" -y
    state=
  fi
  [ -n "$state" ] ||
    az artifact-signing certificate-profile create -g "$GROUP" --account-name "$ACCOUNT" -n "$PROFILE" \
      --profile-type PublicTrust --identity-validation-id "$validation" -o none
  profile_id=$(az artifact-signing certificate-profile show -g "$GROUP" --account-name "$ACCOUNT" -n "$PROFILE" --query id -o tsv)
  app=$(az ad app list --display-name "$APP_NAME" --query '[0].appId' -o tsv)
  sp=$(az ad sp show --id "$app" --query id -o tsv)
  az role assignment create --assignee-object-id "$sp" --assignee-principal-type ServicePrincipal \
    --role "$(role_id 'Certificate Profile Signer')" --scope "$profile_id" -o none
  gh variable set ARTIFACT_SIGNING_PROFILE -R "$REPO" -b "$PROFILE"
  echo "Signing is on for the next Windows build."
}

"${1:?usage: azure-setup.sh accounts|profile}"
