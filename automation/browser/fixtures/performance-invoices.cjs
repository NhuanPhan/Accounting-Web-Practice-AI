const suppliers = [
  { name: "Vật tư Hạ tầng Mẫu", taxCode: "0000026101", item: "Vật tư công trình", unit: "bộ" },
  { name: "Vận tải Hải Đăng Mẫu", taxCode: "0000026102", item: "Dịch vụ vận chuyển", unit: "chuyến" },
  { name: "Kho vận Bến Gió Mẫu", taxCode: "0000026103", item: "Dịch vụ lưu kho", unit: "kiện" },
  { name: "Thiết bị Sông Lam Mẫu", taxCode: "0000026104", item: "Thiết bị thi công", unit: "bộ" },
];

function performanceInvoices() {
  return Array.from({ length: 20 }, (_, index) => {
    const invoice = index + 1;
    const supplier = suppliers[index % suppliers.length];
    const currency = invoice % 5 === 0 ? "USD" : "VND";
    const taxRate = invoice % 2 === 0 ? 8 : 10;
    const money = (amount) => currency === "USD" ? (amount / 100).toFixed(2) : String(amount);
    const day = String(invoice).padStart(2, "0");
    let subtotal = 0;
    const lines = Array.from({ length: 10 + invoice * 6 }, (_, index) => {
      const line = index + 1;
      const quantity = 1 + (line % 12);
      const unitPrice = currency === "USD" ? (invoice + line + 10) * 100 + 50 : (invoice + line + 20) * 1000;
      const amount = quantity * unitPrice;
      subtotal += amount;
      return `
        <HHDVu>
          <THHDVu>${supplier.item} ${day}-${line}</THHDVu>
          <DVTinh>${supplier.unit}</DVTinh>
          <SLuong>${quantity}</SLuong>
          <DGia>${money(unitPrice)}</DGia>
          <ThTien>${money(amount)}</ThTien>
          <TSuat>${taxRate}%</TSuat>
        </HHDVu>`;
    });
    const tax = subtotal * taxRate / 100;
    const xml = `<?xml version="1.0" encoding="UTF-8"?>
<HDon xmlns="urn:synthetic:smartledger:performance">
  <DLHDon>
    <TTChung>
      <PBan>demo-performance</PBan>
      <KHHDon>C26PERF</KHHDon>
      <SHDon>009260${day}</SHDon>
      <NLap>2026-11-${day}</NLap>
      <DVTTe>${currency}</DVTTe>
    </TTChung>
    <NDHDon>
      <NBan><Ten>${supplier.name}</Ten><MST>${supplier.taxCode}</MST></NBan>
      <NMua><Ten>Công ty mua hàng thử nghiệm</Ten><MST>0000026199</MST></NMua>
      <DSHHDVu>${lines.join("")}
      </DSHHDVu>
      <TToan>
        <TgTCThue>${money(subtotal)}</TgTCThue>
        <TgTThue>${money(tax)}</TgTThue>
        <TgTTTBSo>${money(subtotal + tax)}</TgTTTBSo>
      </TToan>
    </NDHDon>
  </DLHDon>
</HDon>
`;
    return {
      name: `perf-invoice-${day}-${currency.toLowerCase()}.xml`,
      mimeType: "application/xml",
      buffer: Buffer.from(xml, "utf8"),
    };
  });
}

module.exports = { performanceInvoices };
