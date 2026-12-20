import { NextRequest, NextResponse } from 'next/server';
import { extractText } from 'unpdf';
import mammoth from 'mammoth';

export const runtime = 'nodejs';
const MAX = 5 * 1024 * 1024;
export async function POST(request: NextRequest) {
  try {
    const form = await request.formData(); const file = form.get('file');
    if (!(file instanceof File)) return NextResponse.json({ error: 'Choose a document first.' }, { status: 400 });
    if (file.size > MAX) return NextResponse.json({ error: 'Documents must be smaller than 5 MB.' }, { status: 413 });
    const name = file.name.toLowerCase(); const buffer = Buffer.from(await file.arrayBuffer()); let text = '';
    if (name.endsWith('.txt')) text = buffer.toString('utf8');
    else if (name.endsWith('.pdf')) { const result = await extractText(new Uint8Array(buffer), { mergePages: true }); text = result.text; }
    else if (name.endsWith('.docx')) { const result = await mammoth.extractRawText({ buffer }); text = result.value; }
    else return NextResponse.json({ error: 'Use a PDF, DOCX, or TXT file.' }, { status: 415 });
    text = text.replace(/\s+/g, ' ').trim().slice(0, 24000);
    if (!text) return NextResponse.json({ error: 'No readable text found. Try a text-based PDF or DOCX.' }, { status: 422 });
    return NextResponse.json({ text });
  } catch { return NextResponse.json({ error: 'This document could not be read. Try another file.' }, { status: 400 }); }
}
