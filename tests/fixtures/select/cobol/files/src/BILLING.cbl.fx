      * Bills an amount: tax and fee, then the line to print.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. BILLING.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-TAX              PIC 9(5).
       01  WS-FEE              PIC 9(5).
       LINKAGE SECTION.
       01  LK-AMOUNT           PIC 9(5).
       01  LK-TOTAL            PIC 9(5).
       PROCEDURE DIVISION USING LK-AMOUNT LK-TOTAL.
       MAIN-PARA.
           CALL "TAXCALC" USING LK-AMOUNT WS-TAX.
           CALL "FEECALC" USING LK-AMOUNT WS-FEE.
           COMPUTE LK-TOTAL = LK-AMOUNT + WS-TAX + WS-FEE.
           GOBACK.
