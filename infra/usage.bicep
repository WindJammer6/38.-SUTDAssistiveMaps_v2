// Lets GitHub read SAM's log, so it can update the usage table in README.md every 2 days:
//   az deployment group create -g sam-test -f infra/usage.bicep
// Reading the bill is allowed in alerts.bicep, because the budget covers the whole subscription.

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: 'sam-test-logs'
}
resource github 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: 'sam-test-github'
}

var logReader = subscriptionResourceId(
  'Microsoft.Authorization/roleDefinitions',
  '73c42c96-874c-492b-b04d-ab87d138a893' // Log Analytics Reader
)
resource access 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(logs.id, github.id, logReader)
  scope: logs
  properties: {
    roleDefinitionId: logReader
    principalId: github.properties.principalId
    principalType: 'ServicePrincipal'
  }
}
