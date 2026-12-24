// Everything SAM needs on Azure, in one resource group:
//   az deployment group create -g sam-test -f infra/main.bicep -p infra/test.bicepparam
// Sized to stay inside Container Apps' free monthly allowance. See stage 5 in PLAN.md.

@description('Short name for this copy of SAM, such as test or live.')
@allowed(['test', 'live'])
param stage string

param location string = resourceGroup().location

@description('The Docker image, such as ghcr.io/someone/sam-bot:abc123')
param image string

@description('GitHub user name and a token that can only read packages.')
param registryUser string
@secure()
param registryToken string

@secure()
param telegramToken string
@secure()
param webhookSecret string
@secure()
param ltaKey string
@secure()
param googleKey string
param llmModel string = 'google_genai:gemini-3.5-flash-lite'

var name = 'sam-${stage}'

// Recent chats, daily limits and updates already handled. Billed per use, with no monthly fee.
resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: 'sam${stage}${uniqueString(resourceGroup().id)}'
  location: location
  kind: 'StorageV2'
  sku: { name: 'Standard_LRS' }
  properties: {
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false // only SAM's own identity gets in, so no password can leak
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
  }

  resource tables 'tableServices' = {
    name: 'default'
    resource table 'tables' = {
      name: 'sam'
    }
  }
}

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${name}-logs'
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    workspaceCapping: { dailyQuotaGb: json('0.05') } // a flood of logs can't use up the credit
  }
}

resource environment 'Microsoft.App/managedEnvironments@2026-07-01' = {
  name: '${name}-env'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
    // Billed only while awake. Wakes in about 6 seconds; the standard kind took 46.
    environmentMode: 'Express'
  }
}

// How SAM signs in to its table without a password. Express doesn't support the built-in kind.
resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: name
  location: location
}

resource app 'Microsoft.App/containerApps@2026-07-01' = {
  name: name
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identity.id}': {} } }
  properties: {
    environmentId: environment.id
    configuration: {
      ingress: { external: true, targetPort: 8080, allowInsecure: false }
      registries: [
        { server: 'ghcr.io', username: registryUser, passwordSecretRef: 'registry-token' }
      ]
      secrets: [
        { name: 'registry-token', value: registryToken }
        { name: 'telegram-token', value: telegramToken }
        { name: 'webhook-secret', value: webhookSecret }
        { name: 'lta-key', value: ltaKey }
        { name: 'google-key', value: googleKey }
      ]
    }
    template: {
      containers: [
        {
          name: 'sam'
          image: image
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: [
            { name: 'TELEGRAM_BOT_TOKEN', secretRef: 'telegram-token' }
            { name: 'WEBHOOK_SECRET', secretRef: 'webhook-secret' }
            { name: 'LTA_ACCOUNT_KEY', secretRef: 'lta-key' }
            { name: 'GOOGLE_API_KEY', secretRef: 'google-key' }
            { name: 'LLM_MODEL', value: llmModel }
            { name: 'TABLE_ENDPOINT', value: storage.properties.primaryEndpoints.table }
            { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId } // which identity to use
          ]
        }
      ]
      scale: {
        minReplicas: 0 // asleep costs nothing
        maxReplicas: 1 // the most this can cost is one copy, always awake
        rules: [{ name: 'http', http: { metadata: { concurrentRequests: '50' } } }]
      }
    }
  }
}

// Lets SAM read and write its table, and nothing else.
var tableContributor = subscriptionResourceId(
  'Microsoft.Authorization/roleDefinitions',
  '0a9a7e1f-b9d0-4cc4-a60d-0319b160aaa3' // Storage Table Data Contributor
)
resource access 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(storage::tables::table.id, identity.id, tableContributor)
  scope: storage::tables::table
  properties: {
    roleDefinitionId: tableContributor
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

output address string = 'https://${app.properties.configuration.ingress.fqdn}'
