      * Computes the tax on an amount.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. TAXCALC.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       COPY RATES.
       LINKAGE SECTION.
       01  LK-AMOUNT           PIC 9(5).
       01  LK-TAX              PIC 9(5).
       PROCEDURE DIVISION USING LK-AMOUNT LK-TAX.
       MAIN-PARA.
           COMPUTE LK-TAX = LK-AMOUNT * TAX-RATE / 100.
           GOBACK.
