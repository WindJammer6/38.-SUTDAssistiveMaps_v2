// Emails the subscription's owner when a month's spending passes US$5, and again at US$20:
//   az deployment sub create -l malaysiawest -f infra/alerts.bicep
// It only warns. Azure for Students' own spending limit is what stops SAM when the credit is used up.
targetScope = 'subscription'

resource budget 'Microsoft.Consumption/budgets@2023-05-01' = {
  name: 'sam-spending'
  properties: {
    category: 'Cost'
    amount: 20
    timeGrain: 'Monthly'
    timePeriod: { startDate: '2026-12-01' }
    notifications: {
      fiveDollars: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 25 // percent of the amount above
        contactEmails: []
        contactRoles: ['Owner']
      }
      twentyDollars: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 100
        contactEmails: []
        contactRoles: ['Owner']
      }
    }
  }
}

// Lets GitHub read the spending, and nothing else here, for the usage table in README.md.
resource github 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: 'sam-test-github'
  scope: resourceGroup('sam-test')
}
var costReader = subscriptionResourceId(
  'Microsoft.Authorization/roleDefinitions',
  '72fafb9e-0641-4937-9268-a91bfd8191a3' // Cost Management Reader
)
resource access 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(subscription().id, github.id, costReader)
  properties: {
    roleDefinitionId: costReader
    principalId: github.properties.principalId
    principalType: 'ServicePrincipal'
  }
}
