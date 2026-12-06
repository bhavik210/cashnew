BHAVIK DESK (HISAB) — RETURN NOTE TABLE LAYOUT UPDATE

આ update માં Return Note ની entry table ને Sale Invoice જેવી visual style માં ગોઠવવામાં આવી છે:
- Pale-blue header row અને consistent cell spacing/borders.
- Description / Piece Details અને Return Piece માટે પહોળા columns.
- Qty, Amount, Discount અને Total માટે યોગ્ય fixed-width columns.
- Numeric entry fields right-aligned.
- 15 entry rows અને automatic Total Amount calculation યથાવત્.
- Existing Return Piece field અને existing database schema જાળવેલ છે.

UPDATE STEPS:
1. Software સંપૂર્ણ બંધ કરો.
2. હાલની kacha_hisab.db ની backup copy બનાવો.
3. ZIP માંથી kacha_hisab.py અને requirements.txt ને software folder માં copy કરો.
4. પહેલાં database ની copy સાથે test folder માં software ચલાવી Return Note entries તથા PDF ચકાસો.
5. યોગ્ય રીતે ચાલે પછી જ live software folder માં update કરો.

IMPORTANT:
- આ ZIP માં live database સામેલ નથી.
- હાલની kacha_hisab.db ને delete/replace ન કરશો.
- આ update Return Note entry table ના visual layout માટે છે; calculation/database behavior ને બદલે નથી.
