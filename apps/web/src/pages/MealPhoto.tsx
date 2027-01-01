import { useEffect, useRef, useState } from 'react';
import { Camera, ImagePlus, ZoomIn, X } from 'lucide-react';

// Keep images separate from meal payloads and synced clinical records.
let database: Promise<IDBDatabase> | undefined;
function openPhotos() {
  if (!database) {
    database = new Promise<IDBDatabase>((resolve, reject) => {
      const request = indexedDB.open('glucotwin-local-photos', 1);
      request.onupgradeneeded = () => request.result.createObjectStore('images');
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
    database.catch(() => { database = undefined; });
  }
  return database;
}

export async function mealPhoto(patient: string, meal: string, value?: Blob | null) {
  const db = await openPhotos();
  return new Promise<Blob | undefined>((resolve, reject) => {
    const tx = db.transaction('images', value === undefined ? 'readonly' : 'readwrite');
    const store = tx.objectStore('images');
    const key = [patient, meal];
    const read = value === undefined ? store.get(key) : undefined;
    if (value === null) store.delete(key);
    else if (value) store.put(value, key);
    tx.oncomplete = () => resolve(read?.result);
    tx.onabort = () => reject(tx.error);
  });
}

async function resize(file: File) {
  if (file.size > 15 * 1024 * 1024) throw new Error('Choose a photo under 15 MB.');
  if (!/^image\/(jpeg|png|webp|heic|heif)$/i.test(file.type)) throw new Error('Choose a supported photo, such as JPEG or PNG.');
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const scale = Math.min(1, 1280 / Math.max(image.naturalWidth, image.naturalHeight));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error();
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    return await new Promise<Blob>((resolve, reject) => canvas.toBlob(
      blob => blob ? resolve(blob) : reject(new Error()), 'image/jpeg', 0.82));
  } finally { URL.revokeObjectURL(url); }
}

function Preview({ image, remove }: { image: Blob; remove: () => void }) {
  const [src, setSrc] = useState('');
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const url = URL.createObjectURL(image);
    setSrc(url);
    return () => URL.revokeObjectURL(url);
  }, [image]);
  if (!src) return null;
  return <div className="mt-2">
    <button type="button" aria-label="Enlarge meal photo" onClick={() => dialog.current?.showModal()} className="focus-ring relative block w-full overflow-hidden rounded-lg">
      <img className="h-36 w-full object-cover" src={src} alt="Meal" />
      <ZoomIn className="absolute bottom-2 right-2 rounded-full bg-white p-1 text-slate-900" size={28} />
    </button>
    <button type="button" className="focus-ring py-2 text-sm font-semibold text-clinical-primary" onClick={remove}>Remove photo</button>
    <dialog ref={dialog} className="m-auto max-w-[94vw] rounded-xl bg-white p-2 backdrop:bg-black/70">
      <button type="button" aria-label="Close photo" className="focus-ring ml-auto block p-2" onClick={() => dialog.current?.close()}><X /></button>
      <img className="max-h-[75vh] max-w-full object-contain" src={src} alt="Enlarged meal" />
    </dialog>
  </div>;
}

export function MealPhotoPicker({ image, onChange, busy, setBusy }: {
  image: Blob | null; onChange: (value: Blob | null) => void; busy: boolean; setBusy: (value: boolean) => void;
}) {
  const [error, setError] = useState('');
  const camera = useRef<HTMLInputElement>(null);
  const gallery = useRef<HTMLInputElement>(null);
  async function load(input: HTMLInputElement) {
    const file = input.files?.[0];
    input.value = '';
    if (!file || busy) return;
    setBusy(true);
    setError('');
    try { onChange(await resize(file)); }
    catch (e) { setError(e instanceof Error && e.message.startsWith('Choose') ? e.message : 'Could not open that photo. Try a JPEG or PNG.'); }
    finally { setBusy(false); }
  }
  const style = 'focus-ring flex items-center justify-center gap-1.5 rounded-md border border-clinical-border bg-white p-2 text-sm font-semibold text-clinical-primary disabled:opacity-50';
  return <div>
    <input hidden ref={camera} type="file" accept="image/*" capture="environment" onChange={e => void load(e.currentTarget)} />
    <input hidden ref={gallery} type="file" accept="image/*" onChange={e => void load(e.currentTarget)} />
    <div className="grid grid-cols-2 gap-2">
      <button type="button" className={style} disabled={busy} onClick={() => camera.current?.click()}><Camera size={17} />Take photo</button>
      <button type="button" className={style} disabled={busy} onClick={() => gallery.current?.click()}><ImagePlus size={17} />Choose photo</button>
    </div>
    <p className="mt-2 text-xs text-clinical-muted">Photos are stored on this device. Only Estimate sends a photo for analysis. Add food requires confirmed carbs.</p>
    {busy && <p role="status">Preparing photo…</p>}
    {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    {image && <Preview image={image} remove={() => onChange(null)} />}
  </div>;
}

export function SavedMealPhoto({ patient, meal }: { patient: string; meal: string }) {
  const [image, setImage] = useState<Blob>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    setImage(undefined);
    void mealPhoto(patient, meal).then(blob => { if (active) setImage(blob); }).catch(() => {});
    return () => { active = false; };
  }, [patient, meal]);
  if (!image) return null;
  return <>
    <Preview image={image} remove={() => {
      void mealPhoto(patient, meal, null).then(() => setImage(undefined)).catch(() => setFailed(true));
    }} />
    {failed && <p role="alert">Could not remove this photo. Try again.</p>}
  </>;
}
