import { expect, test } from '@playwright/test'

for (const fail of [false, true]) {
  test(`admin uploads stages sequentially; conflict=${fail}`, async ({ page }) => {
    const stages: string[] = []
    await page.addInitScript(() => localStorage.setItem('vteki.access-token', 'ui-test-token'))
    await page.route('**/api/**', async (route) => {
      const url = new URL(route.request().url())
      const path = url.pathname.replace(/^\/api/, '')
      if (path === '/auth/me') return route.fulfill({ json: { id: 1, roles: ['admin'], email: 'ui@example.com' } })
      if (path === '/monitoring/dashboard') return route.fulfill({ json: { drift: [], campaign_measurements: [], audit: [], pipeline_runs: [] } })
      if (path === '/dev/demo-upload') {
        const stage = url.searchParams.get('stage')!
        stages.push(stage)
        expect(route.request().headers()['content-type']).toBe('application/zip')
        expect(route.request().postDataBuffer()?.toString()).toBe('mock ZIP')
        await expect(page.getByLabel('Paket demo ZIP')).toBeDisabled()
        if (fail && stage === 'identity') return route.fulfill({ status: 409, json: { detail: 'Demo state conflicts' } })
        return route.fulfill({ json: { status: stage === 'ingest' ? 'ALREADY_DONE' : 'DONE' } })
      }
      return route.fulfill({ json: [] })
    })
    await page.goto('/')
    await page.getByRole('navigation', { name: 'Main navigation' }).getByText('Tinjau Hasil Model').click()
    await page.getByLabel('Paket demo ZIP').setInputFiles({ name: 'SINTETIS-demo100-20261205.zip', mimeType: 'application/zip', buffer: Buffer.from('mock ZIP') })
    await page.getByRole('button', { name: 'Proses paket demo' }).click()
    if (fail) {
      await expect(page.getByRole('alert').filter({ hasText: 'Demo state conflicts' })).toBeVisible()
      expect(stages).toEqual(['validate', 'ingest', 'identity'])
    } else {
      await expect(page.getByText('Paket siap. Gunakan “Buat skor dev sintetis” di bawah.')).toBeVisible()
      expect(stages).toEqual(['validate', 'ingest', 'identity', 'publish'])
      await expect(page.getByText('ingest: ALREADY_DONE')).toBeVisible()
    }
    await expect(page.getByLabel('Paket demo ZIP')).toBeEnabled()
  })
}
