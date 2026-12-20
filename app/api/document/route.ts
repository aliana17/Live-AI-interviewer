// All interview operations are authenticated in FastAPI.
export async function POST() {
  return Response.json({ error: 'This legacy endpoint has been retired. Use the authenticated FastAPI service.' }, { status: 410 });
}
