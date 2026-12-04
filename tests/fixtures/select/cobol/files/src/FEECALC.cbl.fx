      * Computes the fee on an amount.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. FEECALC.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       COPY RATES.
       LINKAGE SECTION.
       01  LK-AMOUNT           PIC 9(5).
       01  LK-FEE              PIC 9(5).
       PROCEDURE DIVISION USING LK-AMOUNT LK-FEE.
       MAIN-PARA.
           COMPUTE LK-FEE = LK-AMOUNT * FEE-RATE / 100.
           GOBACK.
