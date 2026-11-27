// Search within the collection table without reloading the page.
const localSearch=document.getElementById('localSearch');
if(localSearch){localSearch.addEventListener('input',()=>{const query=localSearch.value.toLowerCase();document.querySelectorAll('.filter-row').forEach(row=>row.style.display=row.innerText.toLowerCase().includes(query)?'':'none');});}
const emailFromUrl=new URLSearchParams(window.location.search).get('email');
const emailInput=document.querySelector('form.auth input[name="email"]');
if(emailFromUrl&&emailInput){emailInput.value=emailFromUrl;}
// Confirm the demo checkout action before submitting.
document.querySelectorAll('form[action^="/buy/"]').forEach(form=>form.addEventListener('submit',event=>{if(!confirm('Confirm this demo purchase? No real payment will be taken.'))event.preventDefault();}));
