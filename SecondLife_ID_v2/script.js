// Search within the collection table without reloading the page.
const localSearch=document.getElementById('localSearch');
if(localSearch){localSearch.addEventListener('input',()=>{const query=localSearch.value.toLowerCase();document.querySelectorAll('.filter-row').forEach(row=>row.style.display=row.innerText.toLowerCase().includes(query)?'':'none');});}
const emailFromUrl=new URLSearchParams(window.location.search).get('email');
const emailInput=document.querySelector('form.auth input[name="email"]');
if(emailFromUrl&&emailInput){emailInput.value=emailFromUrl;}
// Confirm the demo checkout action before submitting.
document.querySelectorAll('form[action^="/buy/"]').forEach(form=>form.addEventListener('submit',event=>{if(!confirm('Confirm this demo purchase? No real payment will be taken.'))event.preventDefault();}));
const rentalForm=document.getElementById('rentalRequestForm');
if(rentalForm){
 const startInput=rentalForm.querySelector('[name="start_date"]');
 const durationInput=rentalForm.querySelector('[name="duration"]');
 const returnInput=document.getElementById('expectedReturnDate');
 const rate=Number(rentalForm.dataset.rate);
 const deposit=Number(rentalForm.dataset.deposit);
 const priceType=rentalForm.dataset.priceType;
 const amountOutput=document.getElementById('rentalAmountPreview');
 const depositOutput=document.getElementById('rentalDepositPreview');
 const totalOutput=document.getElementById('rentalTotalPreview');
 const money=value=>`₹${value.toFixed(2)}`;
 const updateRentalQuote=()=>{
  const duration=Number.parseInt(durationInput.value,10);
  const amount=Number.isInteger(duration)&&duration>0?rate*duration:0;
  amountOutput.textContent=money(amount);
  depositOutput.textContent=money(deposit);
  totalOutput.textContent=money(amount+deposit);
  returnInput.value='';
  if(!startInput.value||!Number.isInteger(duration)||duration<1)return;
  const start=new Date(`${startInput.value}T00:00:00`);
  if(Number.isNaN(start.getTime()))return;
  if(priceType==='day')start.setDate(start.getDate()+duration);
  else if(priceType==='week')start.setDate(start.getDate()+duration*7);
  else{
   const day=start.getDate();
   start.setDate(1);
   start.setMonth(start.getMonth()+duration);
   const lastDay=new Date(start.getFullYear(),start.getMonth()+1,0).getDate();
   start.setDate(Math.min(day,lastDay));
  }
  const pad=value=>String(value).padStart(2,'0');
  returnInput.value=`${start.getFullYear()}-${pad(start.getMonth()+1)}-${pad(start.getDate())}`;
 };
 startInput.addEventListener('input',updateRentalQuote);
 durationInput.addEventListener('input',updateRentalQuote);
 updateRentalQuote();
}
document.querySelectorAll('form[action$="/demo-payment"]').forEach(form=>form.addEventListener('submit',event=>{if(!confirm('Complete this DEMO payment? No real money will be transferred.'))event.preventDefault();}));
