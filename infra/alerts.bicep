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
