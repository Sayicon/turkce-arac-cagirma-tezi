# 02 — Araç sözleşmesi

Durum: taslak (2026-10-27)

Bu belge hem eğitim verisinin hem de ileride yazılacak asistan uygulamasının
arayüzüdür (00a, "eğitim harness'in sözleşmesini öğretir"). Uygulama buradaki
adları, şemaları ve sonuç biçimlerini **birebir** kullanmak zorunda.

## 1. Genel kurallar

| Konu | Kural |
|---|---|
| Ad dili | Teknik yapı **İngilizce**: araç/argüman adları (`snake_case`), enum değerleri, kimlikler, hata kodları. Doğal dil **Türkçe**: açıklamalar ve serbest metin değerleri (başlık, not metni, arama sorgusu) kullanıcının söylediği gibi (K-ad, 2026-10-27) |
| Şema biçimi | OpenAI `tools` biçimi, `parameters` = JSON Schema; `additionalProperties: false` |
| Tarih-saat | ISO 8601, ofsetli: `2026-10-28T15:00:00+03:00` |
| Yalnız tarih | `YYYY-MM-DD` |
| Yalnız saat | `HH:MM` (alarm) |
| Kimlikler | Kayıtlar kimlikle güncellenir/silinir; kimlik ancak bir okuma/arama aracının sonucundan gelir, model kimlik **uydurmaz** |
| Opsiyonel argüman | Kullanıcı söylemediyse **yazılmaz** (doğrulayıcı kuralı, 04) |
| Kullanıcı durumu | Kişiler, takvim, yapılacaklar vb. sistem istemine konmaz; yalnız araçlarla okunur (referans belirsizliği bu yolla doğar) |
| Alt küme | Her örnekte bu setten kodla seçilmiş 3–7 araç sunulur |

## 2. Sistem istemi sözleşmesi

Harness her konuşmanın başına şu bloğu koyar (metin taslak; asıl metin 03'te sabitlenecek):

```text
Sen kullanıcının kişisel asistanısın. Türkçe konuş.
Şu an: 2026-10-28 Çarşamba 14:05 (Europe/Istanbul, +03:00)
Cihaz: telefon            # telefon | pc
Belirsizlikte sor: evet   # evet | hayır  (ask_when_unsure)
```

- `Cihaz` alanı araç alt kümesini etkiler (`file_search` yalnız `pc`).
- `Belirsizlikte sor: hayır` iken beklenen davranış 01'de karara bağlanacak.

## 3. Araçlar

İşaretler: **[O]** okuma · **[Y]** yazma · **[!]** geri alınamaz, harness onay ister (K2).

### 3.1 Takvim

```json
{"type": "function", "function": {
  "name": "calendar_create_event",
  "description": "Takvime yeni bir etkinlik ekler.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "title": {"type": "string", "description": "Etkinliğin başlığı."},
      "start": {"type": "string", "description": "Başlangıç. Saatli etkinlikte ISO 8601 tarih-saat (ofsetli); tüm gün etkinliğinde YYYY-MM-DD."},
      "all_day": {"type": "boolean", "description": "Tüm gün sürecek etkinlik. Yalnız kullanıcı belirttiyse."},
      "duration_min": {"type": "integer", "minimum": 1, "description": "Süre (dakika)."},
      "location": {"type": "string", "description": "Yer."},
      "attendee_ids": {"type": "array", "items": {"type": "string"}, "description": "Katılımcıların kişi kimlikleri (contacts_search sonucundan)."}
    },
    "required": ["title", "start"]}}}
```

```json
{"type": "function", "function": {
  "name": "calendar_list_events",
  "description": "Verilen tarih aralığındaki etkinlikleri listeler.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "date_from": {"type": "string", "description": "Başlangıç tarihi, YYYY-MM-DD."},
      "date_to": {"type": "string", "description": "Bitiş tarihi (dahil), YYYY-MM-DD. Yoksa yalnız date_from günü."},
      "query": {"type": "string", "description": "Başlıkta aranacak metin."}
    },
    "required": ["date_from"]}}}
```

```json
{"type": "function", "function": {
  "name": "calendar_find_free_time",
  "description": "Belirli bir günde, istenen süre kadar boş zaman aralıklarını bulur.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "date": {"type": "string", "description": "YYYY-MM-DD."},
      "duration_min": {"type": "integer", "minimum": 1},
      "between": {"type": "string", "enum": ["morning", "afternoon", "evening", "any"], "description": "Gün içindeki dilim."}
    },
    "required": ["date", "duration_min"]}}}
```

```json
{"type": "function", "function": {
  "name": "calendar_update_event",
  "description": "Var olan bir etkinliğin yalnız verilen alanlarını değiştirir.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "event_id": {"type": "string"},
      "title": {"type": "string"},
      "start": {"type": "string"},
      "duration_min": {"type": "integer", "minimum": 1},
      "location": {"type": "string"}
    },
    "required": ["event_id"], "minProperties": 2}}}
```

```json
{"type": "function", "function": {
  "name": "calendar_delete_event",
  "description": "Bir etkinliği siler. Kullanıcı onayı harness tarafından istenir.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {"event_id": {"type": "string"}},
    "required": ["event_id"]}}}
```

[O] `calendar_list_events`, `calendar_find_free_time` · [Y] `calendar_create_event`, `calendar_update_event` · [!] `calendar_delete_event`

### 3.2 Yapılacaklar

```json
{"type": "function", "function": {
  "name": "todo_add",
  "description": "Yapılacaklar listesine madde ekler.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "title": {"type": "string"},
      "priority": {"type": "string", "enum": ["low", "medium", "high"]},
      "due": {"type": "string", "description": "Son tarih: YYYY-MM-DD ya da ISO 8601 tarih-saat."}
    },
    "required": ["title"]}}}
```

```json
{"type": "function", "function": {
  "name": "todo_list",
  "description": "Yapılacakları listeler; istenirse sıralar.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "filter": {"type": "string", "enum": ["all", "open", "today", "overdue", "done"]},
      "sort_by": {"type": "string", "enum": ["priority", "due", "created"]},
      "query": {"type": "string", "description": "Başlıkta aranacak metin."}
    },
    "required": ["filter"]}}}
```

```json
{"type": "function", "function": {
  "name": "todo_update",
  "description": "Bir maddenin yalnız verilen alanlarını değiştirir; tamamlandı işaretlemek için done=true.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "todo_id": {"type": "string"},
      "title": {"type": "string"},
      "priority": {"type": "string", "enum": ["low", "medium", "high"]},
      "due": {"type": "string"},
      "done": {"type": "boolean"}
    },
    "required": ["todo_id"], "minProperties": 2}}}
```

```json
{"type": "function", "function": {
  "name": "todo_delete",
  "description": "Bir maddeyi siler. Kullanıcı onayı harness tarafından istenir.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {"todo_id": {"type": "string"}},
    "required": ["todo_id"]}}}
```

[O] `todo_list` · [Y] `todo_add`, `todo_update` · [!] `todo_delete`

### 3.3 Hatırlatıcı ve alarm

Ayrım: **hatırlatıcı** belirli bir anda bir metni hatırlatır (tek sefer);
**alarm** saat çalar, günlere göre tekrarlanabilir. Model ikisini karıştırmamalı.

```json
{"type": "function", "function": {
  "name": "reminder_create",
  "description": "Belirli bir anda kullanıcıya bir metni hatırlatır.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "text": {"type": "string"},
      "time": {"type": "string", "description": "ISO 8601 tarih-saat (ofsetli). Saat zorunlu."}
    },
    "required": ["text", "time"]}}}
```

```json
{"type": "function", "function": {
  "name": "reminder_list",
  "description": "Kurulu hatırlatıcıları listeler.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {"query": {"type": "string"}},
    "required": []}}}
```

```json
{"type": "function", "function": {
  "name": "reminder_delete",
  "description": "Bir hatırlatıcıyı siler. Kullanıcı onayı harness tarafından istenir.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {"reminder_id": {"type": "string"}},
    "required": ["reminder_id"]}}}
```

```json
{"type": "function", "function": {
  "name": "alarm_set",
  "description": "Alarm kurar.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "time": {"type": "string", "pattern": "^([01]\\d|2[0-3]):[0-5]\\d$", "description": "HH:MM, 24 saat."},
      "date": {"type": "string", "description": "Tek seferlik alarmın günü, YYYY-MM-DD. Yoksa saatin ilk geldiği an."},
      "repeat_days": {"type": "array", "items": {"type": "string", "enum": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]}, "uniqueItems": true},
      "label": {"type": "string"}
    },
    "required": ["time"]}}}
```

```json
{"type": "function", "function": {
  "name": "alarm_delete",
  "description": "Bir alarmı siler. Kullanıcı onayı harness tarafından istenir.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {"alarm_id": {"type": "string"}},
    "required": ["alarm_id"]}}}
```

`alarm_list` bilinçli olarak yok: alarmı silmek için kimlik gerekir, onu
`alarm_set` sonucu ya da 3.6'daki genel listeleme verir. (§6 açık soru 4)

[O] `reminder_list` · [Y] `reminder_create`, `alarm_set` · [!] `reminder_delete`, `alarm_delete`

### 3.4 Kişiler

```json
{"type": "function", "function": {
  "name": "contacts_search",
  "description": "Kişi rehberinde ad, takma ad ya da ilişkiye göre arar (ör. 'annem', 'Ahmet').",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {"query": {"type": "string"}},
    "required": ["query"]}}}
```

[O] Referans belirsizliğinin ana kaynağı: 0 sonuç → "bulamadım", 1 → devam, 2+ → sor.

### 3.5 Hafıza ve dosya araması (K3)

```json
{"type": "function", "function": {
  "name": "memory_search",
  "description": "Kullanıcının geçmiş konuşmaları, notları ve görsellerinde anlamsal arama yapar.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "query": {"type": "string"},
      "types": {"type": "array", "items": {"type": "string", "enum": ["conversation", "note", "image"]}, "uniqueItems": true},
      "date_from": {"type": "string", "description": "YYYY-MM-DD."},
      "date_to": {"type": "string", "description": "YYYY-MM-DD."},
      "limit": {"type": "integer", "minimum": 1, "maximum": 10}
    },
    "required": ["query"]}}}
```

```json
{"type": "function", "function": {
  "name": "file_search",
  "description": "Bilgisayardaki dosyalarda ad ya da içerikle arar. Yalnız PC'de.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "query": {"type": "string"},
      "file_type": {"type": "string", "enum": ["document", "spreadsheet", "presentation", "pdf", "image", "code", "other"]},
      "modified_after": {"type": "string", "description": "YYYY-MM-DD."}
    },
    "required": ["query"]}}}
```

[O] ikisi de. Asıl ölçülen davranış: sonuca dayanmak, boş/alakasız sonuçta
"bulamadım" demek, sonuçta olmayan ayrıntıyı eklememek.

## 4. Araç sonucu sözleşmesi

Her araç sonucu `role: tool` mesajında tek bir JSON nesnesidir.

Başarılı:
```json
{"ok": true, "data": { ... }}
```

Başarısız:
```json
{"ok": false, "error": {"code": "...", "message": "Türkçe kısa açıklama"}}
```

| `code` | Ne zaman | Modelden beklenen |
|---|---|---|
| `user_declined` | [!] işlemde kullanıcı harness onayını reddetti | Tekrar denemez; işlemin yapılmadığını kısaca söyler |
| `not_found` | Kimlik geçersiz / kayıt yok | Uydurmaz; bulunamadığını söyler, gerekirse sorar |
| `invalid_argument` | Şema dışı değer | Düzeltilebiliyorsa düzeltir, yoksa kullanıcıya sorar |
| `conflict` | Takvimde çakışma | Çakışmayı söyler, ne yapılacağını sorar |
| `unavailable` | Araç bu cihazda yok / geçici hata | Yapamadığını söyler |

Okuma araçlarının `data` biçimi:

| Araç | `data` |
|---|---|
| `calendar_list_events` | `{"events": [{"event_id", "title", "start", "duration_min?", "location?"}]}` |
| `calendar_find_free_time` | `{"slots": [{"start", "end"}]}` |
| `todo_list` | `{"todos": [{"todo_id", "title", "priority?", "due?", "done"}]}` |
| `reminder_list` | `{"reminders": [{"reminder_id", "text", "time"}]}` |
| `contacts_search` | `{"contacts": [{"contact_id", "name", "relation?", "phone_masked?"}]}` |
| `memory_search` | `{"results": [{"type", "date", "snippet", "source?", "score"}]}` |
| `file_search` | `{"files": [{"path", "name", "modified", "file_type"}]}` |

Yazma araçları oluşturdukları/değiştirdikleri kaydı kimliğiyle döndürür
(`{"event": {...}}`, `{"todo": {...}}` vb.). Silme: `{"deleted_id": "..."}`.

Simülasyon notu: veri üretiminde bu sonuçları **kod** tohumdaki sahte kullanıcı
durumundan üretir (K4). Kişi adları ve içerikler uydurma, gerçek kişisel veri yok.

## 5. Örnek gidişat (biçimi göstermek için)

Kullanıcı: *"Ahmet'le yarınki toplantıyı iptal et"* — takvimde yarın Ahmet'li iki toplantı var.

```json
[
  {"role": "user", "content": "Ahmet'le yarınki toplantıyı iptal et"},
  {"role": "assistant", "tool_calls": [{"name": "calendar_list_events",
    "arguments": {"date_from": "2026-10-29", "query": "Ahmet"}}]},
  {"role": "tool", "name": "calendar_list_events", "content":
    "{\"ok\": true, \"data\": {\"events\": [{\"event_id\": \"ev_41\", \"title\": \"Ahmet ile bütçe toplantısı\", \"start\": \"2026-10-29T10:00:00+03:00\"}, {\"event_id\": \"ev_57\", \"title\": \"Ahmet ve ekip haftalık\", \"start\": \"2026-10-29T16:30:00+03:00\"}]}}"},
  {"role": "assistant", "content": "Yarın Ahmet'le iki toplantınız var: 10:00'daki bütçe toplantısı ve 16:30'daki haftalık ekip toplantısı. Hangisini iptal edeyim?"}
]
```

Tohumdaki karar alanları (K5): `hedef: etkinlik · aday: 2 · eksik: [] · karar: sor`.

## 6. Açık sorular

1. ~~**Ad dili.**~~ **Kararlaştı (2026-10-27):** teknik yapı İngilizce, doğal dil Türkçe
   (§1). Gerekçe: Qwen3 araç çağırmayı İngilizce adlarla öğrenmiş; `ituperceptron` seti
   aynı ayrımı yapıyor; uygulama kodu İngilizce. Enum'ların da İngilizce olması
   "Lost in Execution"ın Türkçe için beklediği hatayı (Türkçe ifadenin enum/kimlik
   alanına sızması: `priority: "yüksek"`) **ölçülebilir** kılar. MASSIVE-Agents tr-TR
   de İngilizce ad kullanıyor (`alarm.set`, kontrol edildi); farklılıklar specs/00'da.
2. **`all_day`** tutulsun mu? "Cuma izinliyim, takvime yaz" gerçekçi; doğrulayıcıya
   küçük bir dal ekliyor.
3. **Güncelleme/silme kimlikle** → çoğu iş 2 adımlı (bul → değiştir). K4 ile uyumlu,
   ama tek adımlık "ada göre sil" kısayolu yok. Bilinçli tercih.
4. **`alarm_list`** eklensin mi? (Öneri: pilotta yok.)
5. Not/alışveriş listesi kapsamda değil; istenirse `todo` üstüne `list_name` alanıyla eklenebilir.
6. ~~Kapsam dışı istekler~~ **Kararlaştı:** mesaj gönderme, hava durumu, web araması
   için araç yok → `cagirma` sınıfında "bunu yapamam" negatifleri. Ek iş değil (yalnız
   matristeki hücreler) ve bu kararı harness veremez: "hiçbir araç uymuyor" kararı
   isteği anlamayı gerektirir. bilalabic'teki `tool_unavailable` ve BFCL IrrelAcc ile aynı sınıf.

## 7. Değerlendirmeye ayrılmış araçlar (E3 — eğitimde HİÇ görülmez)

Bu bölümdeki araçlar eğitim tohumlarına ne hedef ne çeldirici olarak girer (`harness/tools.py`
bu başlığın altını ayrı yükler). Yalnız `bolum="degerlendirme"` tohumlarında kullanılır ve modelin
**görmediği bir aracın şemasını okuyup kullanabildiğini** ölçer. Aynı alanlar kapsam dışı havuzuna da
girmez (eğitim "not alma isteğine yapamam de" öğretirse değerlendirmeyle çelişir).

Üç kip: araç sunulmuş + bilgi tam → çağır · araç sunulmuş + zorunlu bilgi eksik → sor ·
**araç sunulmamış → yapamam** (aynı istek; araç varlığına göre davranışın değiştiğini ölçer).

```json
{"type": "function", "function": {
  "name": "note_create",
  "description": "Yeni bir not oluşturur.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "title": {"type": "string", "description": "Notun başlığı."},
      "content": {"type": "string", "description": "Notun metni."},
      "tags": {"type": "array", "items": {"type": "string"}, "description": "Etiketler."}
    },
    "required": ["title", "content"]}}}
```

```json
{"type": "function", "function": {
  "name": "timer_set",
  "description": "Geri sayım zamanlayıcısı başlatır.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "duration_min": {"type": "integer", "minimum": 1, "maximum": 1440, "description": "Süre (dakika)."},
      "label": {"type": "string", "description": "Zamanlayıcının adı."}
    },
    "required": ["duration_min"]}}}
```

```json
{"type": "function", "function": {
  "name": "expense_add",
  "description": "Harcama kaydı ekler.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "amount": {"type": "number", "minimum": 0, "description": "Tutar (TL)."},
      "category": {"type": "string", "enum": ["food", "transport", "bills", "shopping", "health", "entertainment", "other"]},
      "description": {"type": "string", "description": "Kısa açıklama."},
      "date": {"type": "string", "description": "YYYY-MM-DD. Yoksa bugün."}
    },
    "required": ["amount", "category"]}}}
```

```json
{"type": "function", "function": {
  "name": "shopping_list_add",
  "description": "Alışveriş listesine ürün ekler.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "items": {"type": "array", "items": {"type": "string"}, "minItems": 1, "description": "Ürünler."},
      "list_name": {"type": "string", "description": "Liste adı (ör. market, eczane)."}
    },
    "required": ["items"]}}}
```

```json
{"type": "function", "function": {
  "name": "habit_log",
  "description": "Bir alışkanlığın bugün (ya da verilen günde) yapıldığını kaydeder.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {
      "habit": {"type": "string", "description": "Alışkanlığın adı (ör. kitap okuma)."},
      "date": {"type": "string", "description": "YYYY-MM-DD. Yoksa bugün."},
      "amount": {"type": "number", "description": "Miktar (ör. sayfa, dakika, bardak)."}
    },
    "required": ["habit"]}}}
```

```json
{"type": "function", "function": {
  "name": "note_search",
  "description": "Notlarda arama yapar.",
  "parameters": {"type": "object", "additionalProperties": false,
    "properties": {"query": {"type": "string"}},
    "required": ["query"]}}}
```
